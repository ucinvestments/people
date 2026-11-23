"""Verify pre-rollout databases retain data while gaining directory coverage."""

import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import app
from database.connection import get_db_connection
from database.migrations.runner import MigrationRunner
from database.organization_chart import initialize_organization_chart
from database.setup import setup_database


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL for PostgreSQL tests")
class UcCoverageTests(unittest.TestCase):
    def setUp(self):
        database_url = os.environ["TEST_DATABASE_URL"]
        schema = "uc_coverage_test_" + uuid4().hex
        with psycopg.connect(database_url) as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

        def clean_schema():
            with psycopg.connect(database_url) as connection:
                connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

        self.addCleanup(clean_schema)
        options = conninfo_to_dict(database_url).get("options", "")
        isolated_url = make_conninfo(database_url, options=f"{options} -c search_path={schema}".strip())
        environment = patch.dict(os.environ, {"DATABASE_URL": isolated_url})
        environment.start()
        self.addCleanup(environment.stop)
        self.db = get_db_connection()
        self.client = app.test_client()

    def test_upgrade_and_rerun_preserve_canonical_nodes(self):
        MigrationRunner(self.db).migrate_up("002")
        initialize_organization_chart(self.db)
        existing = self.client.get("/api/directory/root").get_json()
        original = {item["id"]: item["name"] for item in existing["children"]}
        self.assertEqual(len(original), 3)

        setup_database()
        chart = self.client.get("/api/directory/root").get_json()
        original_names = {item["id"]: item["name"] for item in chart["children"] if item["id"] in original}
        self.assertEqual(original_names, original)
        by_name = {item["name"]: item["id"] for item in chart["children"]}
        self.assertIn("UC Academic Senate", by_name)
        self.assertIn("UC Office of the President", by_name)

        expected = {
            "UC Campuses": 10,
            "UC Academic Health Centers": 6,
            "National Laboratory Oversight": 3,
            "UC Systemwide Programs": 7,
        }
        for branch, count in expected.items():
            with self.subTest(branch=branch):
                path = f"/api/directory/organizations/{by_name[branch]}"
                self.assertEqual(len(self.client.get(path).get_json()["children"]), count)

        # Rollback removes the migration marker while retaining nodes with operational references.
        migration = MigrationRunner(self.db)
        coverage_path = dict(migration.get_available_migrations())["003"]
        migration.rollback_migration("003", coverage_path)
        setup_database()
        self.assertEqual(self.client.get("/api/directory/root").get_json(), chart)
