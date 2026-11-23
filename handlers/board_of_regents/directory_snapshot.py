"""Read the official roster of governor-appointed UC Regents."""

import argparse
import json
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup
from bs4.element import Tag

from config import SCRAPER_SETTINGS
from ingestion.snapshot import SnapshotError, validate_snapshot


MEMBERS_URL = "https://regents.universityofcalifornia.edu/about/members-and-advisors/"
PROFILE_PATH = re.compile(r"/about/members-and-advisors/bios/([a-z0-9]+(?:-[a-z0-9]+)*)\.html")
FULL_DATE = r"[A-Za-z]+ \d{1,2}, \d{4}"
TERM = re.compile(
    r"\b(?:appointed by governor|re[- ]?appointed)\b"
    r"(?P<description>[^.;]*?)\bterm (?:expiring|ending) "
    rf"(?P<end>{FULL_DATE})\b",
    re.IGNORECASE,
)
EFFECTIVE_DATE = re.compile(rf"\beffective (?P<date>{FULL_DATE})\b", re.IGNORECASE)


def _profile(href):
    url = urlsplit(urljoin(MEMBERS_URL, href))
    match = PROFILE_PATH.fullmatch(url.path)
    if url.scheme != "https" or url.netloc != urlsplit(MEMBERS_URL).netloc or match is None:
        raise SnapshotError("Expected a Regents biography in the Appointed Regents section")
    return match.group(1), urljoin(MEMBERS_URL, url.path)


def _date(value):
    try:
        return datetime.strptime(value, "%B %d, %Y").date().isoformat()
    except ValueError as error:
        raise SnapshotError("Invalid date in a Regent's published term") from error


def _current_term(description):
    terms = list(TERM.finditer(description))
    if not terms:
        raise SnapshotError("Expected a precisely dated term for an appointed Regent")
    latest = terms[-1]
    if re.search(r"\bre[- ]?appointed\b", description[latest.end():], re.IGNORECASE):
        raise SnapshotError("The latest reappointment needs a published term end date")
    effective = EFFECTIVE_DATE.search(latest.group("description"))
    return {
        "start_date": _date(effective.group("date")) if effective else None,
        "end_date": _date(latest.group("end")),
    }


def _appointed_rows(html):
    soup = BeautifulSoup(html, "lxml")
    marker = soup.select_one("h2 a#appointed")
    if marker is None:
        raise SnapshotError("The official page is missing the Appointed Regents section")
    rows = []
    for element in marker.parent.next_siblings:
        if not isinstance(element, Tag):
            continue
        if element.name == "h2":
            if element.select_one("a#ex-officio") is not None and rows:
                return rows
            break
        text = element.get_text(" ", strip=True)
        if not text:
            continue
        link = element.find("a", href=True)
        if link is not None and link["href"] == "#top" and text == link.get_text(" ", strip=True):
            continue
        if element.name != "p" or link is None:
            raise SnapshotError("Unexpected content in the Appointed Regents section")
        name = link.get_text(" ", strip=True)
        if not name or not text.startswith(name):
            raise SnapshotError("Expected a linked member name at the start of a Regents row")
        description = text[len(name):].lstrip()
        if re.match(r"Student Regent(?:-designate)?\b", description, re.IGNORECASE):
            continue  # The source has included a student-role row in this section.
        if not re.match(r"Appointed by Governor\b", description, re.IGNORECASE):
            raise SnapshotError("An Appointed Regents row lacks a governor appointment")
        key, biography = _profile(link["href"])
        rows.append((key, name, biography, _current_term(description)))
    raise SnapshotError("The official page is missing a full Appointed Regents section")


def build_snapshot(html, observed_on):
    people = []
    appointments = []
    for key, published_name, biography, term in _appointed_rows(html):
        people.append({
            "key": key,
            "first_name": None,
            "last_name": published_name,
            "evidence_url": biography,
        })
        appointments.append({
            "key": key,
            "person": key,
            "position": "appointed-regent",
            **term,
            "is_public": True,
            "evidence_url": MEMBERS_URL,
        })

    return validate_snapshot({
        "version": 1,
        "source": "uc-regents-appointed",
        "observed_on": observed_on,
        "complete": True,
        "synthetic": False,
        "organizations": [{"key": "regents", "path": ["regents"], "evidence_url": MEMBERS_URL}],
        "people": people,
        "positions": [{
            "key": "appointed-regent",
            "organization": "regents",
            "title": "Appointed Regent",
            "is_public": True,
            "evidence_url": MEMBERS_URL,
        }],
        "appointments": appointments,
        "reporting": [],
    })


def fetch_snapshot():
    response = requests.get(
        MEMBERS_URL,
        headers={"User-Agent": SCRAPER_SETTINGS["user_agent"]},
        timeout=SCRAPER_SETTINGS["timeout"],
    )
    response.raise_for_status()
    if response.url != MEMBERS_URL:
        raise SnapshotError("The official roster redirected to an unexpected URL")
    return build_snapshot(response.text, datetime.now(timezone.utc).date().isoformat())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        snapshot = fetch_snapshot()
    except (SnapshotError, requests.RequestException) as error:
        parser.exit(1, f"Cannot build Regents snapshot: {error}\n")
    print(json.dumps(snapshot, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
