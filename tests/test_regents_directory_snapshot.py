"""Verify the official source adapter with synthetic membership rows."""

import unittest
from pathlib import Path

from handlers.board_of_regents.directory_snapshot import build_snapshot
from ingestion.snapshot import SnapshotError


FIXTURE = Path(__file__).parent / "fixtures/board_of_regents/appointed_members.html"


class RegentsSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.html = FIXTURE.read_text(encoding="utf-8")

    def test_uses_appointed_cohort_bio_keys_and_explicit_effective_terms(self):
        snapshot = build_snapshot(self.html, "2026-11-22")
        self.assertTrue(snapshot["complete"])
        self.assertEqual(snapshot["organizations"][0]["path"], ["regents"])
        self.assertEqual([person["key"] for person in snapshot["people"]], ["fixture-alder", "fixture-bay"])
        alder = snapshot["people"][0]
        self.assertEqual(" ".join(filter(None, (alder["first_name"], alder["last_name"]))), "Alexis van Alder")
        self.assertTrue(snapshot["people"][0]["evidence_url"].endswith("/bios/fixture-alder.html"))
        self.assertEqual([role["title"] for role in snapshot["positions"]], ["Appointed Regent"])
        self.assertEqual(
            [(entry["person"], entry["start_date"], entry["end_date"]) for entry in snapshot["appointments"]],
            [("fixture-alder", "2024-07-03", "2031-03-01"), ("fixture-bay", None, "2037-03-01")],
        )
        self.assertEqual(snapshot["reporting"], [])

    def test_rejects_a_truncated_membership_section(self):
        truncated = self.html.split('<h2><a id="ex-officio">', 1)[0]
        with self.assertRaisesRegex(SnapshotError, "missing a full Appointed Regents section"):
            build_snapshot(truncated, "2026-11-22")

    def test_latest_reappointment_requires_precise_expiry(self):
        ambiguous = self.html.replace("March 1, 2037", "some time in 2037")
        with self.assertRaisesRegex(SnapshotError, "latest reappointment"):
            build_snapshot(ambiguous, "2026-11-22")
