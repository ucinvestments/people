"""Behavior tests for the UC Investments staff source adapter."""

from datetime import date
import unittest

from handlers.ucop.uc_investments.staff_snapshot import build_snapshot


def staff_table(*rows):
    body = "".join(
        "<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>"
        for row in rows
    )
    return "<table><tr><th>Name</th><th>Title</th><th>Group</th></tr>" + body + "</table>"


class UCInvestmentsStaffSnapshotTests(unittest.TestCase):
    rows = (
        ("Example, Avery", "Analyst", "Public Equity"),
        ("Sample, Casey", "Analyst", "Fixed Income"),
        ("Demo, Riley", "Risk Officer", "Risk Management"),
        ("Fixture, Morgan", "Data Analyst", "Data Management and Analytics"),
    )

    def test_records_only_supported_groups_and_preserves_local_identity(self):
        when = date(2026, 1, 1)
        snapshot = build_snapshot(staff_table(*self.rows, ("Other, Jamie", "Director", "Another Group")), when)
        self.assertEqual(len(snapshot["appointments"]), 4)
        self.assertEqual(snapshot["reporting"], [])
        position = next(position for position in snapshot["positions"] if position["title"] == "Risk Officer")
        self.assertEqual(position["organization"], "risk-management")

        again = build_snapshot(staff_table(*reversed(self.rows)), when)
        self.assertEqual(
            {person["key"] for person in snapshot["people"]},
            {person["key"] for person in again["people"]},
        )

    def test_missing_covered_group_rejects_the_snapshot(self):
        with self.assertRaisesRegex(ValueError, "missing a covered group"):
            build_snapshot(staff_table(*self.rows[:-1]), date(2026, 1, 1))
