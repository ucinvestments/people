"""Read the two elected Academic Council leadership appointments."""

import hashlib
import json
import re
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

from config import SCRAPER_SETTINGS
from ingestion.snapshot import SnapshotError, validate_snapshot


LEADERSHIP_URL = "https://senate.universityofcalifornia.edu/contact-us/index.html"
ROLES = {
    "Chair": ("chair", "Academic Council Chair"),
    "Vice Chair": ("vice-chair", "Academic Council Vice Chair"),
}
TERM_HEADING = re.compile(r"(\d{4})\s*[-–]\s*(\d{4})\s+Leadership and Staff")
CONTACT_LINK = re.compile(r"mailto:([a-z0-9._+-]+@[a-z0-9.-]+\.[a-z]{2,})", re.IGNORECASE)


def build_snapshot(html, observed_on):
    soup = BeautifulSoup(html, "lxml")
    headings = [
        (tag, match)
        for tag in soup.find_all("h2")
        if (match := TERM_HEADING.fullmatch(" ".join(tag.stripped_strings)))
    ]
    if len(headings) != 1:
        raise SnapshotError("Expected one dated Academic Senate leadership roster")
    heading, term = headings[0]
    start_year, end_year = (int(year) for year in term.groups())
    table = heading.find_next_sibling()
    if end_year != start_year + 1 or table is None or table.name != "table":
        raise SnapshotError("Expected a single academic-year term and leadership table")

    roles = {}
    for cell in table.select("td"):
        lines = list(cell.stripped_strings)
        if len(lines) < 2 or lines[1] not in ROLES:
            continue
        role_key, title = ROLES[lines[1]]
        contact = cell.find("a", href=CONTACT_LINK)
        if contact is None or role_key in roles:
            raise SnapshotError("Expected one published person for each elected leadership role")
        mailbox = CONTACT_LINK.fullmatch(contact["href"])
        if mailbox is None:
            raise SnapshotError("Expected an individual institutional contact link")
        person_key = hashlib.sha256(mailbox[1].lower().encode("utf-8")).hexdigest()
        roles[role_key] = (title, person_key, lines[0])
    if len(roles) != len(ROLES) or len({role[1] for role in roles.values()}) != len(ROLES):
        raise SnapshotError("Expected distinct Academic Council Chair and Vice Chair occupants")

    return validate_snapshot({
        "version": 1,
        "source": "uc-academic-council-leadership",
        "observed_on": observed_on,
        "complete": True,
        "synthetic": False,
        "organizations": [{
            "key": "senate", "path": ["academic-senate"], "evidence_url": LEADERSHIP_URL,
        }],
        "people": [
            {
                "key": person_key,
                "first_name": None,
                "last_name": name,
                "evidence_url": LEADERSHIP_URL,
            }
            for _, person_key, name in roles.values()
        ],
        "positions": [
            {
                "key": role_key,
                "organization": "senate",
                "title": title,
                "is_public": True,
                "evidence_url": LEADERSHIP_URL,
            }
            for role_key, (title, _, _) in roles.items()
        ],
        "appointments": [
            {
                "key": f"{role_key}:{start_year}:{person_key}",
                "person": person_key,
                "position": role_key,
                "start_date": f"{start_year:04d}-09-01",
                "end_date": f"{end_year:04d}-08-31",
                "is_public": True,
                "evidence_url": LEADERSHIP_URL,
            }
            for role_key, (_, person_key, _) in roles.items()
        ],
        "reporting": [],
    })


def fetch_snapshot():
    response = requests.get(
        LEADERSHIP_URL,
        headers={"User-Agent": SCRAPER_SETTINGS["user_agent"]},
        timeout=SCRAPER_SETTINGS["timeout"],
    )
    response.raise_for_status()
    if response.url != LEADERSHIP_URL:
        raise SnapshotError("The official roster redirected to an unexpected URL")
    return build_snapshot(response.text, datetime.now(timezone.utc).date().isoformat())


def main():
    try:
        snapshot = fetch_snapshot()
    except (SnapshotError, requests.RequestException) as error:
        raise SystemExit(f"Cannot build Academic Council snapshot. {error}") from error
    print(json.dumps(snapshot, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
