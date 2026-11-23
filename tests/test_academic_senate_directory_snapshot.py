"""Protect the Academic Council snapshot against incomplete or ambiguous rosters."""

import unittest

from handlers.academic_senate.directory_snapshot import build_snapshot
from ingestion.snapshot import SnapshotError


ROSTER = """
<h2>2026-2027 Leadership and Staff</h2>
<table>
  <tr><td><strong>Example Tan</strong><br>Chair<br>
    <a href="mailto:example.tan@example.invalid">Example contact</a></td></tr>
  <tr><td><strong>Fictitious Saleh</strong><br>Vice Chair<br>
    <a href="mailto:fictitious.saleh@example.invalid">Example contact</a></td></tr>
  <tr><td><strong>Sample Lee</strong><br>Analyst<br>
    <a href="mailto:sample.lee@example.invalid">Example contact</a></td></tr>
</table>
"""


class AcademicSenateSnapshotTests(unittest.TestCase):
    def test_snapshot_links_two_people_to_dated_roles(self):
        snapshot = build_snapshot(ROSTER, "2026-11-01")
        names = {person["key"]: person["last_name"] for person in snapshot["people"]}
        appointments = {
            appointment["position"]: names[appointment["person"]]
            for appointment in snapshot["appointments"]
        }
        self.assertEqual(appointments, {"chair": "Example Tan", "vice-chair": "Fictitious Saleh"})
        self.assertEqual(
            {(appointment["start_date"], appointment["end_date"]) for appointment in snapshot["appointments"]},
            {("2026-09-01", "2027-08-31")},
        )
        self.assertEqual(snapshot["reporting"], [])
        self.assertNotIn("mailto:", str(snapshot))
        self.assertNotIn("@example.invalid", str(snapshot))

        successor_roster = ROSTER.replace(
            "2026-2027", "2027-2028"
        ).replace("<br>Chair<br>", "<br>Vice Chair<br>").replace(
            "Fictitious Saleh</strong><br>Vice Chair", "Fictitious Saleh</strong><br>Chair"
        )
        next_snapshot = build_snapshot(successor_roster, "2027-11-01")
        self.assertEqual({person["key"]: person["last_name"] for person in next_snapshot["people"]}, names)

    def test_missing_or_duplicate_officer_is_rejected(self):
        for role in ("Chair", "Absent"):
            with self.subTest(role=role), self.assertRaises(SnapshotError):
                build_snapshot(ROSTER.replace("Vice Chair", role), "2026-11-01")
