"""Validate the versioned directory snapshot format."""

import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit


class SnapshotError(ValueError):
    """A snapshot cannot be used until its source data is corrected."""


RECORD_FIELDS = {
    "organizations": ("path",),
    "people": ("first_name", "last_name"),
    "positions": ("organization", "title", "is_public"),
    "appointments": ("person", "position", "is_public"),
    "reporting": ("position", "supervisor", "is_public"),
}
DURATION_FIELDS = ("start_date", "end_date")
KEY_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")


def _one_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SnapshotError(f"Duplicate JSON property: {key}")
        result[key] = value
    return result


def load_snapshot(path):
    """Read a UTF-8 snapshot and reject duplicate JSON properties."""
    try:
        return validate_snapshot(json.loads(
            Path(path).read_text(encoding="utf-8"), object_pairs_hook=_one_object
        ))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SnapshotError(f"Cannot read snapshot: {exc}") from exc


def _object(value, location, required, optional=()):
    if not isinstance(value, dict):
        raise SnapshotError(f"{location} must be an object")
    missing = set(required) - value.keys()
    unknown = value.keys() - set(required) - set(optional)
    if missing:
        raise SnapshotError(f"{location} is missing properties: {', '.join(sorted(missing))}")
    if unknown:
        raise SnapshotError(f"{location} has unknown properties: {', '.join(sorted(unknown))}")


def _key(value, location):
    if not isinstance(value, str) or not KEY_PATTERN.fullmatch(value):
        raise SnapshotError(f"{location} must be a stable key of 1 to 128 characters")


def _text(value, location, limit):
    if (not isinstance(value, str) or not value.strip()
            or len(value) > limit
            or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise SnapshotError(f"{location} must be nonblank text of up to {limit} characters")


def _boolean(value, location):
    if type(value) is not bool:
        raise SnapshotError(f"{location} must be true or false")


def _date(value, location):
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise SnapshotError(f"{location} must use YYYY-MM-DD") from exc
    if value != parsed.isoformat():
        raise SnapshotError(f"{location} must use YYYY-MM-DD")
    return parsed


def _evidence(value, location):
    _text(value, location, 2048)
    try:
        url = urlsplit(value)
        if (url.scheme == "https" and url.hostname and url.username is None
                and url.password is None and not any(char.isspace() for char in value)):
            return
    except ValueError:
        pass
    raise SnapshotError(f"{location} must be an absolute HTTPS URL without credentials")


def _reference(value, records, location):
    _key(value, location)
    if value not in records:
        raise SnapshotError(f"{location} refers to a record missing from this snapshot")


def validate_snapshot(snapshot):
    """Validate and normalize one source-local snapshot."""
    _object(snapshot, "snapshot", ("version", "source", "observed_on", "complete", "synthetic", *RECORD_FIELDS))
    if type(snapshot["version"]) is not int or snapshot["version"] != 1:
        raise SnapshotError("Snapshot version must be 1")
    _key(snapshot["source"], "source")
    _date(snapshot["observed_on"], "observed_on")
    _boolean(snapshot["complete"], "complete")
    _boolean(snapshot["synthetic"], "synthetic")

    groups = {}
    for group, fields in RECORD_FIELDS.items():
        if not isinstance(snapshot[group], list):
            raise SnapshotError(f"{group} must be an array")
        groups[group] = {}
        optional = DURATION_FIELDS if group in {"appointments", "reporting"} else ()
        if group == "reporting":
            optional += ("reporting_context",)
        for index, record in enumerate(snapshot[group]):
            location = f"{group}[{index}]"
            _object(record, location, ("key", "evidence_url", *fields), optional)
            _key(record["key"], f"{location}.key")
            _evidence(record["evidence_url"], f"{location}.evidence_url")
            if record["key"] in groups[group]:
                raise SnapshotError(f"{location} duplicates a {group} key")
            groups[group][record["key"]] = {**dict.fromkeys(optional), **record}

    _validate_records(groups)
    return {**snapshot, **{group: list(records.values()) for group, records in groups.items()}}


def _validate_records(groups):
    for key, record in groups["organizations"].items():
        if not isinstance(record["path"], list):
            raise SnapshotError(f"organizations.{key}.path must be an array of chart slugs")
        for slug in record["path"]:
            _text(slug, f"organizations.{key}.path", 255)

    for key, record in groups["people"].items():
        for field in ("first_name", "last_name"):
            if record[field] is not None:
                _text(record[field], f"people.{key}.{field}", 100)
        if record["first_name"] is None and record["last_name"] is None:
            raise SnapshotError(f"people.{key} must have at least one name")

    for key, record in groups["positions"].items():
        _reference(record["organization"], groups["organizations"], f"positions.{key}.organization")
        _text(record["title"], f"positions.{key}.title", 255)
        _boolean(record["is_public"], f"positions.{key}.is_public")

    for key, record in groups["appointments"].items():
        _reference(record["person"], groups["people"], f"appointments.{key}.person")
        _reference(record["position"], groups["positions"], f"appointments.{key}.position")
        _boolean(record["is_public"], f"appointments.{key}.is_public")
        if record["is_public"] and not groups["positions"][record["position"]]["is_public"]:
            raise SnapshotError(f"appointments.{key} cannot be public under a restricted position")
        _duration(record, f"appointments.{key}")

    for key, record in groups["reporting"].items():
        _reference(record["position"], groups["positions"], f"reporting.{key}.position")
        _reference(record["supervisor"], groups["positions"], f"reporting.{key}.supervisor")
        _boolean(record["is_public"], f"reporting.{key}.is_public")
        if record["reporting_context"] is not None:
            _text(record["reporting_context"], f"reporting.{key}.reporting_context", 255)
        if record["is_public"] and any(
            not groups["positions"][record[field]]["is_public"] for field in ("position", "supervisor")
        ):
            raise SnapshotError(f"reporting.{key} cannot be public with a restricted position")
    _validate_reporting(groups["reporting"])


def _duration(record, location):
    start = date.min if record["start_date"] is None else _date(record["start_date"], f"{location}.start_date")
    end = date.max if record["end_date"] is None else _date(record["end_date"], f"{location}.end_date")
    if end < start:
        raise SnapshotError(f"{location}.end_date precedes its start date")
    return start, end


def _validate_reporting(records):
    """Reject cycles during shared effective dates, including unknown bounds."""
    graph = {}
    for key, record in records.items():
        start, end = _duration(record, f"reporting.{key}")
        graph.setdefault(record["position"], []).append((record["supervisor"], start, end))

    for position, edges in graph.items():
        frontier = edges.copy()
        visited = set()
        while frontier:
            visit = current, start, end = frontier.pop()
            if visit in visited:
                continue
            visited.add(visit)
            if current == position:
                raise SnapshotError(f"Reporting cycle with overlapping dates at position {position}")
            for supervisor, next_start, next_end in graph.get(current, ()):
                intersection = max(start, next_start), min(end, next_end)
                if intersection[0] <= intersection[1]:
                    frontier.append((supervisor, *intersection))
