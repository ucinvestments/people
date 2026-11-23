"""Exercise canonical preservation and rollback on PostgreSQL."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import app
from database.connection import get_connection
from database.setup import setup_database
from ingestion.postgres import apply_snapshot
from ingestion.snapshot import SnapshotError


FIXTURE = Path(__file__).parent / "fixtures/ingestion/uc_investments_demo.json"


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to run PostgreSQL tests")
class SnapshotImportTests(unittest.TestCase):
    def setUp(self):
        database_url = os.environ["TEST_DATABASE_URL"]
        schema = "ingestion_test_" + uuid4().hex
        with psycopg.connect(database_url) as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

        def remove_schema():
            with psycopg.connect(database_url) as connection:
                connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

        self.addCleanup(remove_schema)
        options = conninfo_to_dict(database_url).get("options", "")
        test_url = make_conninfo(database_url, options=f"{options} -c search_path={schema}".strip())
        environment = patch.dict(os.environ, {
            "DATABASE_URL": test_url,
            "UC_ORGANISATIONS_EDITOR_KEY": "synthetic-review-key",
        })
        environment.start()
        self.addCleanup(environment.stop)
        setup_database()
        self.snapshot = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.client = app.test_client()
        self.editor = {"Authorization": "Bearer synthetic-review-key"}

    def review_items(self):
        response = self.client.get("/api/directory/reviews", headers=self.editor)
        self.assertEqual(response.status_code, 200)
        return response.json["items"]

    def test_repeat_import_retains_canonical_appointments_and_reviewed_edits(self):
        apply_snapshot(self.snapshot)
        with get_connection() as connection:
            record_id, = connection.execute("""
                SELECT record_id
                FROM directory_source_records
                WHERE source_key = %s AND record_kind = 'appointment' AND external_id = 'analyst-appointment'
            """, (self.snapshot["source"],)).fetchone()
            connection.execute("""
                UPDATE directory_appointments
                SET end_date = DATE '2025-02-01', editor_updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
            """, (record_id,))

        self.snapshot["observed_on"] = "2026-11-23"
        result = apply_snapshot(self.snapshot)
        self.assertEqual(result.created, 0)
        with get_connection() as connection:
            person_count, = connection.execute("""
                SELECT count(*) FROM people WHERE first_name = 'Example' AND last_name = 'Analyst'
            """).fetchone()
            roles = connection.execute("""
                SELECT appointment.id, appointment.end_date::text
                FROM directory_appointments appointment
                JOIN people ON people.id = appointment.person_id
                WHERE people.first_name = 'Example' AND people.last_name = 'Analyst'
            """).fetchall()
        self.assertEqual(person_count, 1)
        self.assertEqual(len(roles), 2)
        self.assertIn((record_id, "2025-02-01"), roles)

    def test_conflict_rolls_back_new_rows_in_the_same_snapshot(self):
        apply_snapshot(self.snapshot)
        self.snapshot["observed_on"] = "2026-11-23"
        self.snapshot["people"].append({
            "key": "late-new-record", "first_name": "New", "last_name": "Example",
            "evidence_url": "https://example.invalid/people/late-new-record",
        })
        self.snapshot["positions"][0]["title"] = "Unreviewed Title"
        with self.assertRaisesRegex(SnapshotError, "require review"):
            apply_snapshot(self.snapshot)
        with get_connection() as connection:
            retained, = connection.execute("SELECT count(*) FROM people").fetchone()
            titles = connection.execute("SELECT title FROM directory_positions").fetchall()
        self.assertEqual(retained, 2)
        self.assertIn(("Demonstration Adviser",), titles)
        self.assertNotIn(("Unreviewed Title",), titles)
        self.assertEqual(self.client.get("/api/directory/reviews").status_code, 401)
        item, = self.review_items()
        self.assertEqual(item["issue"], "source_conflict")
        self.assertEqual(item["details"]["incoming"]["title"], "Unreviewed Title")
        path = f"/api/directory/reviews/{item['id']}"
        with self.assertRaises(SnapshotError):
            apply_snapshot(self.snapshot)
        self.assertEqual(self.review_items()[0]["id"], item["id"])
        self.assertEqual(self.client.put(
            path, headers=self.editor, json={"revision": item["revision"]}
        ).status_code, 200)
        with self.assertRaises(SnapshotError):
            apply_snapshot(self.snapshot)
        self.assertEqual(self.review_items(), [])
        self.snapshot["positions"][0]["title"] = "Different Unreviewed Title"
        with self.assertRaises(SnapshotError):
            apply_snapshot(self.snapshot)
        reopened, = self.review_items()
        self.assertEqual(reopened["id"], item["id"])
        self.assertEqual(self.client.put(
            path, headers=self.editor, json={"revision": item["revision"]}
        ).status_code, 409)

    def test_missing_appointment_is_queued_until_it_reappears_and_keeps_canonical_role(self):
        apply_snapshot(self.snapshot)
        missing = self.snapshot["appointments"].pop(0)
        self.snapshot["observed_on"] = "2026-11-23"
        apply_snapshot(self.snapshot)
        item, = self.review_items()
        self.assertEqual(item["issue"], "missing_appointment")
        self.assertEqual(item["external_id"], missing["key"])
        with get_connection() as connection:
            count, = connection.execute("SELECT count(*) FROM directory_appointments").fetchone()
        self.assertEqual(count, 3)
        self.snapshot["appointments"].append(missing)
        apply_snapshot(self.snapshot)
        self.assertEqual(self.review_items(), [])

    def test_cross_source_name_matches_are_candidates_with_separate_canonical_people(self):
        apply_snapshot(self.snapshot)
        self.snapshot["source"] = "second-synthetic-source"
        self.snapshot["observed_on"] = "2026-11-23"
        apply_snapshot(self.snapshot)
        items = self.review_items()
        self.assertTrue(items)
        self.assertTrue(all(item["issue"] == "possible_duplicate" for item in items))
        analyst = next(item for item in items if item["external_id"] == "demo-person")
        self.assertEqual(len(analyst["details"]["candidate_person_ids"]), 1)
        self.assertNotIn(analyst["canonical_id"], analyst["details"]["candidate_person_ids"])

    def test_rejects_reporting_cycle_across_snapshots(self):
        apply_snapshot(self.snapshot)
        self.snapshot["observed_on"] = "2026-11-23"
        self.snapshot["reporting"] = [{
            "key": "reverse-reporting",
            "position": "branch-director",
            "supervisor": "branch-analyst",
            "is_public": True,
            "evidence_url": "https://example.invalid/reporting/director",
        }]
        with self.assertRaisesRegex(SnapshotError, "cycle in the directory"):
            apply_snapshot(self.snapshot)
