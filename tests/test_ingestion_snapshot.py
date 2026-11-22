"""Exercise the source snapshot boundary without a database."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ingestion.snapshot import SnapshotError, validate_snapshot


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/ingestion/uc_investments_demo.json"


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_incomplete_snapshot_validates_but_cannot_apply(self):
        self.snapshot["complete"] = False
        with tempfile.TemporaryDirectory() as folder:
            snapshot_path = Path(folder) / "partial.json"
            snapshot_path.write_text(json.dumps(self.snapshot), encoding="utf-8")
            command = [sys.executable, "-m", "ingestion", str(snapshot_path)]
            dry_run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            apply = subprocess.run(command + ["--apply"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(dry_run.returncode, 0, dry_run.stderr)
        self.assertIn("(partial)", dry_run.stdout)
        self.assertEqual(apply.returncode, 1)
        self.assertIn("partial snapshot cannot be applied", apply.stderr)

    def test_rejects_invalid_references_and_visibility(self):
        cases = (
            ("appointments", "person", "missing-person", "record missing"),
            ("positions", "is_public", False, "restricted position"),
        )
        for group, field, value, error in cases:
            with self.subTest(group=group, field=field):
                snapshot = copy.deepcopy(self.snapshot)
                snapshot[group][0][field] = value
                with self.assertRaisesRegex(SnapshotError, error):
                    validate_snapshot(snapshot)

    def test_reporting_cycles_depend_on_effective_dates(self):
        line = self.snapshot["reporting"][0]
        line["start_date"] = "2023-01-01"
        line["end_date"] = "2024-01-01"
        reverse = {
            **line,
            "key": "later-reverse",
            "position": line["supervisor"],
            "supervisor": line["position"],
            "start_date": "2024-01-02",
            "end_date": None,
        }
        self.snapshot["reporting"].append(reverse)
        self.assertEqual(len(validate_snapshot(self.snapshot)["reporting"]), 2)
        reverse["start_date"] = "2024-01-01"
        with self.assertRaisesRegex(SnapshotError, "cycle"):
            validate_snapshot(self.snapshot)
