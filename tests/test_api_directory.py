"""Integration coverage for directory visibility and appointment corrections."""

import hashlib
import json
import os
import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import app
from database import get_db_connection
from database.setup import setup_database


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to run PostgreSQL tests")
class DirectoryTests(unittest.TestCase):
    def setUp(self):
        database_url = os.environ["TEST_DATABASE_URL"]
        schema = "directory_test_" + uuid4().hex
        with psycopg.connect(database_url) as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

        def clean_schema():
            with psycopg.connect(database_url) as connection:
                connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

        self.addCleanup(clean_schema)
        options = conninfo_to_dict(database_url).get("options", "")
        test_url = make_conninfo(database_url, options=f"{options} -c search_path={schema}".strip())
        environment = patch.dict(os.environ, {
            "DATABASE_URL": test_url,
            "UC_ORGANISATIONS_EDITOR_KEY": "synthetic-editor-key",
        })
        environment.start()
        self.addCleanup(environment.stop)
        setup_database()
        os.environ.pop("UC_ORGANISATIONS_EDITOR_ACCOUNTS", None)
        self.client = app.test_client()
        self.editor = {"Authorization": "Bearer synthetic-editor-key"}

        root = self.client.get("/api/directory/root")
        self.assertEqual(root.status_code, 200)
        self.root = root.json["organization"]["id"]

    def _build_directory_fixture(self):
        with get_db_connection().get_cursor() as cursor:
            cursor.execute("""
                INSERT INTO organizations(parent_id, name, slug)
                VALUES (%s, 'Example Unit A', 'example-a'), (%s, 'Example Unit B', 'example-b')
                RETURNING id
            """, (self.root, self.root))
            first_org, second_org = [row["id"] for row in cursor.fetchall()]
            cursor.execute("""
                INSERT INTO people(first_name, last_name, bio)
                VALUES ('Example', 'Appointee', 'Restricted biography'),
                    ('Example', 'Supervisor', NULL), ('Example', 'Private', NULL)
                RETURNING id
            """)
            appointee, supervisor, private_person = [row["id"] for row in cursor.fetchall()]
            cursor.execute("""
                INSERT INTO directory_positions(organization_id, title)
                VALUES (%s, 'Research Fellow'), (%s, 'Lecturer'), (%s, 'Research Director'),
                    (%s, 'Restricted Role')
                RETURNING id
            """, (first_org, second_org, first_org, first_org))
            first_role, second_role, supervisor_role, restricted_role = [
                row["id"] for row in cursor.fetchall()
            ]
            cursor.execute("""
                INSERT INTO directory_appointments(person_id, position_id, is_public)
                VALUES (%s, %s, TRUE), (%s, %s, TRUE), (%s, %s, TRUE), (%s, %s, FALSE),
                    (%s, %s, FALSE)
                RETURNING id
            """, (
                appointee, first_role, appointee, second_role, supervisor, supervisor_role,
                appointee, restricted_role, private_person, restricted_role,
            ))
            first_appointment = cursor.fetchone()["id"]
            cursor.execute("""
                INSERT INTO directory_reporting_lines(position_id, supervisor_position_id, is_public)
                VALUES (%s, %s, TRUE), (%s, %s, FALSE)
            """, (first_role, supervisor_role, second_role, supervisor_role))
            cursor.execute("SELECT CURRENT_DATE AS today")
            today = cursor.fetchone()["today"]
        return {
            "person_id": appointee,
            "private_person": private_person,
            "supervisor_id": supervisor,
            "first_org": first_org,
            "second_org": second_org,
            "first_role": first_role,
            "first_appointment": first_appointment,
            "today": today,
        }

    def test_public_profile_and_rosters_expose_only_published_roles(self):
        sample = self._build_directory_fixture()
        person_id = sample["person_id"]
        profile = self.client.get(f"/api/directory/people/{person_id}").get_json()
        self.assertEqual(profile["person"], {"id": person_id, "name": "Example Appointee"})
        appointments = {
            appointment["position"]["title"]: appointment
            for appointment in profile["appointments"]
        }
        self.assertEqual(set(appointments), {"Research Fellow", "Lecturer"})
        self.assertEqual(
            appointments["Research Fellow"]["supervisor"]["people"],
            [{"id": sample["supervisor_id"], "name": "Example Supervisor"}],
        )
        self.assertIsNone(appointments["Lecturer"]["supervisor"])
        private_response = self.client.get(f"/api/directory/people/{sample['private_person']}")
        self.assertEqual(private_response.status_code, 404)

        for organization in (sample["first_org"], sample["second_org"]):
            roster = self.client.get(f"/api/directory/organizations/{organization}").json["roster"]
            self.assertIn(person_id, [item["person"]["id"] for item in roster])
            self.assertNotIn(sample["private_person"], [item["person"]["id"] for item in roster])
        self.assertEqual(
            self.client.get("/api/directory/search?q=Research+Fellow").json["results"],
            [{"id": person_id, "name": "Example Appointee", "kind": "person"}],
        )
        self.assertEqual(self.client.get("/api/directory/search?q=Restricted").json["results"], [])
        self.assertEqual(self.client.get("/api/directory/search?q=Example+Private").json["results"], [])

    def test_editor_changes_visibility_and_appointment_dates(self):
        sample = self._build_directory_fixture()
        person_url = f"/api/directory/people/{sample['person_id']}"
        appointment_url = f"/api/directory/appointments/{sample['first_appointment']}"
        yesterday = (sample["today"] - timedelta(days=1)).isoformat()
        self.assertEqual(self.client.put(appointment_url, json={"is_public": False}).status_code, 401)
        ended = self.client.put(appointment_url, headers=self.editor, json={"end_date": yesterday})
        self.assertEqual(ended.status_code, 200)
        appointments = self.client.get(person_url).json["appointments"]
        historical = next(item for item in appointments if item["id"] == ended.json["id"])
        self.assertEqual(historical["end_date"], yesterday)
        self.assertFalse(historical["current"])

        next_start = (sample["today"] + timedelta(days=1)).isoformat()
        future = self.client.post("/api/directory/appointments", headers=self.editor, json={
            "person_id": sample["person_id"], "position_id": sample["first_role"],
            "start_date": next_start, "is_public": True,
        })
        self.assertEqual(future.status_code, 201)
        roster = self.client.get(f"/api/directory/organizations/{sample['first_org']}").json["roster"]
        self.assertNotIn(sample["person_id"], [item["person"]["id"] for item in roster])

        reopened = self.client.put(appointment_url, headers=self.editor, json={"end_date": None})
        self.assertEqual(reopened.status_code, 200)
        appointments = self.client.get(person_url).json["appointments"]
        restored = next(item for item in appointments if item["id"] == ended.json["id"])
        self.assertIsNone(restored["end_date"])
        self.assertTrue(restored["current"])

        hidden = self.client.put(appointment_url, headers=self.editor, json={"is_public": False})
        self.assertEqual(hidden.status_code, 200)
        public_ids = [item["id"] for item in self.client.get(person_url).json["appointments"]]
        self.assertIn(future.json["id"], public_ids)
        self.assertNotIn(ended.json["id"], public_ids)

    def test_named_editor_is_restricted_and_audit_records_the_actor(self):
        sample = self._build_directory_fixture()
        person = self.client.get(f"/api/directory/people/{sample['person_id']}").json
        other = next(item for item in person["appointments"] if item["organization"]["id"] == sample["second_org"])
        allowed_path = f"/api/directory/appointments/{sample['first_appointment']}"
        other_path = f"/api/directory/appointments/{other['id']}"
        token = "synthetic-named-editor"
        accounts = {"example-steward": {
            "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
            "organization_ids": [sample["first_org"]],
        }}
        headers = {"Authorization": "Bearer " + token}
        day = sample["today"].isoformat()

        with patch.dict(os.environ, {"UC_ORGANISATIONS_EDITOR_ACCOUNTS": json.dumps(accounts)}):
            self.assertEqual(self.client.put(allowed_path, headers=self.editor, json={"end_date": day}).status_code, 401)
            self.assertEqual(self.client.put(other_path, headers=headers, json={"end_date": day}).status_code, 404)
            self.assertEqual(self.client.post("/api/people", headers=headers, json={}).status_code, 403)
            self.assertEqual(self.client.put(allowed_path, headers=headers, json={"end_date": day}).status_code, 200)

        with get_db_connection().get_cursor() as cursor:
            cursor.execute("""
                SELECT appointment_id, editor_name, previous_state->>'end_date' AS old_date,
                    new_state->>'end_date' AS new_date
                FROM directory_appointment_audit
            """)
            self.assertEqual(cursor.fetchall(), [{
                "appointment_id": sample["first_appointment"],
                "editor_name": "example-steward",
                "old_date": None,
                "new_date": day,
            }])
