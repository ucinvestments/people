"""Integration coverage for the chart and organization editor."""

import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import app
from database.setup import setup_database


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to run PostgreSQL tests")
class OrganizationChartTests(unittest.TestCase):
    def setUp(self):
        database_url = os.environ["TEST_DATABASE_URL"]
        schema = "investments_test_" + uuid4().hex
        with psycopg.connect(database_url) as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

        def drop_test_schema():
            with psycopg.connect(database_url) as connection:
                connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

        self.addCleanup(drop_test_schema)
        options = conninfo_to_dict(database_url).get("options", "")
        test_url = make_conninfo(database_url, options=f"{options} -c search_path={schema}".strip())
        environment = patch.dict(os.environ, {
            "DATABASE_URL": test_url,
            "UC_ORGANISATIONS_EDITOR_KEY": "synthetic-editor-key",
        })
        environment.start()
        self.addCleanup(environment.stop)
        setup_database()
        self.client = app.test_client()
        self.editor = {"Authorization": "Bearer synthetic-editor-key"}

    def test_saved_edits_survive_reload_and_setup(self):
        response = self.client.get("/api/organizations/chart")
        self.assertEqual(response.status_code, 200)
        root = response.get_json()
        self.assertIn("The Regents of the University of California", [node["name"] for node in root["children"]])

        created = self.client.post("/api/organizations", headers=self.editor, json={
            "parent_id": int(root["id"]),
            "name": "Example Investment Team",
        })
        self.assertEqual(created.status_code, 201)
        record_id = created.get_json()["id"]
        change = {"id": record_id, "updates": {"name": "Renamed Investment Team"}}
        self.assertEqual(self.client.put("/api/organizations", json=change).status_code, 401)
        updated = self.client.put("/api/organizations", headers=self.editor, json=change)
        self.assertEqual(updated.status_code, 200)

        setup_database()
        reloaded = app.test_client().get("/api/organizations/chart").get_json()
        self.assertEqual(reloaded["id"], root["id"])
        records = [node for node in reloaded["children"] if node["id"] == str(record_id)]
        self.assertEqual([node["name"] for node in records], ["Renamed Investment Team"])
