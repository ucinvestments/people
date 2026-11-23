"""Exercise scheduled refreshes against an isolated PostgreSQL schema."""

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import psycopg
import requests
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from database.connection import get_connection
from database.setup import setup_database
from ingestion.postgres import apply_snapshot
from ingestion.refresh import SOURCES, main
from ingestion.snapshot import load_snapshot


SOURCE = "uc-investments-staff-listing"
FIXTURE = Path(__file__).parent / "fixtures/ingestion/uc_investments_demo.json"


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to run PostgreSQL tests")
class ScheduledRefreshTests(unittest.TestCase):
    def setUp(self):
        database_url = os.environ["TEST_DATABASE_URL"]
        schema_name = "refresh_test_" + uuid4().hex
        schema = sql.Identifier(schema_name)
        with psycopg.connect(database_url) as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(schema))

        def remove_schema():
            with psycopg.connect(database_url) as connection:
                connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

        self.addCleanup(remove_schema)
        options = conninfo_to_dict(database_url).get("options", "")
        test_url = make_conninfo(database_url, options=f"{options} -c search_path={schema_name}".strip())
        environment = patch.dict(os.environ, {"DATABASE_URL": test_url})
        environment.start()
        self.addCleanup(environment.stop)
        setup_database()

    def invoke(self, *arguments):
        stdout = io.StringIO()
        argv = ["ingestion.refresh", *arguments, "--source", SOURCE]
        with patch("sys.argv", argv), redirect_stdout(stdout):
            exit_code = main()
        return exit_code, json.loads(stdout.getvalue())

    def test_validates_when_due_and_keeps_last_good_directory_on_failure(self):
        original = load_snapshot(FIXTURE)
        original["source"] = SOURCE
        self.assertEqual(apply_snapshot(original).created, 9)

        candidate = load_snapshot(FIXTURE)
        candidate.update(source=SOURCE, synthetic=False, observed_on="2026-11-23")
        candidate["positions"][0]["title"] = "Candidate title"
        with TemporaryDirectory() as staging, patch.dict(SOURCES, {SOURCE: lambda: candidate}):
            code, result = self.invoke("run", "--stage-dir", staging)
            self.assertEqual(code, 0)
            self.assertEqual(result["outcome"], "validated")
            self.assertEqual(result["appointment_count"], 3)
            staged = load_snapshot(Path(staging) / result["staged_file"])
            self.assertEqual(staged["positions"][0]["title"], "Candidate title")
            code, result = self.invoke("run", "--stage-dir", staging)
            self.assertEqual((code, result["outcome"]), (0, "not_due"))

        def fail_fetch():
            raise requests.ConnectionError("Internal detail that must stay out of the run history")

        with patch.dict(SOURCES, {SOURCE: fail_fetch}):
            code, result = self.invoke("run", "--force")
        self.assertEqual((code, result["failure_code"]), (1, "fetch_failed"))
        self.assertEqual(set(result), {"source", "outcome", "failure_code"})

        with TemporaryDirectory() as config_dir:
            config = Path(config_dir) / "intervals.json"
            config.write_text(json.dumps({SOURCE: 48}), encoding="utf-8")
            code, status = self.invoke("--config", str(config), "status")
        self.assertEqual(code, 0)
        self.assertEqual(status["last_outcome"], "failed")
        self.assertEqual(status["last_failure"], "fetch_failed")
        self.assertIsNotNone(status["last_validated_at"])
        self.assertEqual(status["latest_applied_observation"], original["observed_on"])
        self.assertEqual(status["last_validated_observation"], candidate["observed_on"])
        self.assertTrue(status["unapplied_observation"])
        self.assertEqual(
            datetime.fromisoformat(status["next_due_at"]) - datetime.fromisoformat(status["last_attempt_at"]),
            timedelta(hours=48),
        )
        with get_connection() as connection:
            titles = set(connection.execute("SELECT title FROM directory_positions").fetchall())
        self.assertIn(("Demonstration Adviser",), titles)
        self.assertNotIn(("Candidate title",), titles)

    def test_overlapping_workers_skip_the_same_source(self):
        with get_connection() as connection:
            connection.execute(
                "SELECT pg_advisory_xact_lock(hashtext('directory-refresh'), hashtext(%s))", (SOURCE,)
            )
            with patch.dict(SOURCES, {SOURCE: lambda: self.fail("A locked source reached its fetcher")}):
                code, result = self.invoke("run", "--force")
        self.assertEqual((code, result["outcome"]), (0, "busy"))
        code, status = self.invoke("status")
        self.assertEqual(code, 0)
        self.assertIsNone(status["last_attempt_at"])
        self.assertEqual(status["publication_status"], "missing")
