"""Produce a reviewable snapshot from the official UC Investments staff listing."""

import hashlib
import json
import unicodedata
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

STAFF_URL = "https://www.ucop.edu/investment-office/staff-listing.html"
GROUP_PATHS = {
    "Public Equity": ["cio", "investment-management", "public-equity"],
    "Fixed Income": ["cio", "investment-management", "fixed-income"],
    "Risk Management": ["cio", "risk-management"],
    "Data Management and Analytics": ["cio", "investment-services", "data-analytics"],
}


def build_snapshot(html, observed_on):
    """Read exact group matches only and fail closed on incomplete source rows."""
    soup = BeautifulSoup(html, "html.parser")
    matching_tables = []
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if rows and _cells(rows[0]) == ["Name", "Title", "Group"]:
            matching_tables.append(rows[1:])
    if len(matching_tables) != 1:
        raise ValueError("Expected one UC Investments table with Name, Title, and Group columns.")

    organizations = {}
    people, positions, appointments = {}, [], []
    for row in matching_tables[0]:
        cells = _cells(row)
        if not cells or not any(cells):
            continue
        if len(cells) != 3:
            raise ValueError("A staff row has an unexpected number of columns.")

        full_name, title, group = cells
        if group not in GROUP_PATHS:
            continue
        last_name, delimiter, first_name = full_name.partition(",")
        first_name, last_name = first_name.strip(), last_name.strip()
        if not delimiter or not first_name or not last_name or not title:
            raise ValueError(f"A staff row in {group} is missing a structured name or title.")

        # The source has no row IDs. Keep this identifier local to this adapter.
        identity = unicodedata.normalize("NFC", f"{last_name}, {first_name}").casefold()
        key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        if key in people:
            raise ValueError("A staff name appears more than once in the covered groups.")

        path = GROUP_PATHS[group]
        org_key = path[-1]
        organizations[org_key] = {"key": org_key, "path": path, "evidence_url": STAFF_URL}
        people[key] = {
            "key": key,
            "first_name": first_name,
            "last_name": last_name,
            "evidence_url": STAFF_URL,
        }
        positions.append({
            "key": key,
            "organization": org_key,
            "title": title,
            "is_public": True,
            "evidence_url": STAFF_URL,
        })
        appointments.append({
            "key": key,
            "person": key,
            "position": key,
            "is_public": True,
            "evidence_url": STAFF_URL,
        })

    if len(organizations) != len(GROUP_PATHS):
        raise ValueError("The staff directory is missing a covered group.")

    return {
        "version": 1,
        "source": "uc-investments-staff-listing",
        "observed_on": observed_on.isoformat(),
        "complete": True,
        "synthetic": False,
        "organizations": list(organizations.values()),
        "people": list(people.values()),
        "positions": positions,
        "appointments": appointments,
        "reporting": [],
    }


def _cells(row):
    return [
        " ".join(cell.get_text(" ", strip=True).split())
        for cell in row.find_all(["td", "th"], recursive=False)
    ]


def fetch_snapshot():
    response = requests.get(STAFF_URL, timeout=15)
    response.raise_for_status()
    if response.url != STAFF_URL:
        raise ValueError("The official staff listing redirected to an unexpected URL.")
    return build_snapshot(response.text, datetime.now(timezone.utc).date())


def main():
    try:
        snapshot = fetch_snapshot()
    except (requests.RequestException, ValueError) as error:
        raise SystemExit(str(error)) from error
    print(json.dumps(snapshot, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
