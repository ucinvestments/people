"""Apply validated directory snapshots in one PostgreSQL transaction."""

from dataclasses import dataclass
from datetime import date, datetime, time, timezone

from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from database.connection import get_connection
from database.organization_chart import CHART_ROOT_PATH
from database.repositories import directory_review

from .snapshot import SnapshotError, validate_snapshot


ENTITIES = {
    "organizations": ("organization", "organizations"),
    "people": ("person", "people"),
    "positions": ("position", "directory_positions"),
    "appointments": ("appointment", "directory_appointments"),
    "reporting": ("reporting_line", "directory_reporting_lines"),
}
IDENTITY_FIELDS = {
    "appointments": ("person_id", "position_id", "start_date"),
    "reporting": ("position_id", "supervisor_position_id", "start_date"),
}


@dataclass
class ImportResult:
    created: int = 0
    reused: int = 0


class _SourceConflict(SnapshotError):
    def __init__(self, message, kind, record, binding):
        super().__init__(message)
        self.kind = kind
        self.record = record
        self.binding = binding


class _CanonicalConflict(SnapshotError):
    pass


def apply_snapshot(snapshot):
    """Import new stable keys and preserve reviewed canonical values on refresh."""
    snapshot = validate_snapshot(snapshot)
    if not snapshot["complete"]:
        raise SnapshotError("A partial snapshot cannot be applied")

    source = snapshot["source"]
    observed = datetime.combine(date.fromisoformat(snapshot["observed_on"]), time(), timezone.utc)
    conflict = None
    with get_connection() as connection, connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (source,))
        cursor.execute("""
            SELECT MAX(observed_at) AS latest FROM directory_source_records WHERE source_key = %s
        """, (source,))
        latest = cursor.fetchone()["latest"]
        if latest is not None and latest > observed:
            raise SnapshotError("Snapshot predates the latest observation for this source")

        try:
            with connection.transaction():
                result = _apply_records(cursor, source, observed, snapshot)
        except _SourceConflict as error:
            # The savepoint has rolled back the snapshot. Keep the review item under the source lock.
            conflict = error
            directory_review.record_issue(
                cursor, source, error.kind, error.record["key"], "source_conflict",
                error.binding["record_id"], error.record["evidence_url"],
                {
                    "previous": error.binding["observed_payload"],
                    "incoming": _source_payload(error.record),
                },
                observed.date(),
            )
    if conflict is not None:
        raise conflict
    return result


def _apply_records(cursor, source, observed, snapshot):
    result = ImportResult()
    bindings = {}
    for group, (kind, table) in ENTITIES.items():
        bindings[group] = {}
        for record in snapshot[group]:
            identifier, created = _apply_record(
                cursor, source, observed, group, kind, table, record, bindings
            )
            bindings[group][record["key"]] = identifier
            if created:
                result.created += 1
            else:
                result.reused += 1
        directory_review.clear_issues(
            cursor, source, kind, "source_conflict", list(bindings[group]), observed.date()
        )
    directory_review.track_missing_appointments(
        cursor, source, list(bindings["appointments"]), observed.date()
    )
    return result


def _source_payload(record):
    return {field: value for field, value in record.items() if field not in {"key", "evidence_url"}}


def _apply_record(cursor, source, observed, group, kind, table, record, bindings):
    key = (source, kind, record["key"])
    payload = _source_payload(record)
    cursor.execute("""
        SELECT record_id, observed_payload
        FROM directory_source_records
        WHERE source_key = %s AND record_kind = %s AND external_id = %s
    """, key)
    binding = cursor.fetchone()
    created = False
    if binding is not None:
        identifier = binding["record_id"]
        saved = _read_record(cursor, table, {"id": identifier})
        if saved is None:
            raise _SourceConflict(
                f"The canonical {kind} for key {record['key']} is missing. Review the binding.",
                kind, record, binding,
            )
        if binding["observed_payload"] != payload:
            incoming = _canonical_values(cursor, group, record, bindings)
            if not _matches(saved, incoming):
                raise _SourceConflict(
                    f"Source changes to {kind} {record['key']} require review", kind, record, binding
                )
    else:
        payload_values = _canonical_values(cursor, group, record, bindings)
        if group == "organizations":
            identifier = payload_values["id"]
        else:
            try:
                identifier, created = _insert_record(cursor, group, table, payload_values)
            except _CanonicalConflict as error:
                raise _SourceConflict(
                    str(error), kind, record, {"record_id": None, "observed_payload": None}
                ) from error
        if group == "people":
            candidates = directory_review.duplicate_person_ids(
                cursor, source, record["first_name"], record["last_name"]
            )
            if candidates:
                directory_review.record_issue(
                    cursor, source, kind, record["key"], "possible_duplicate",
                    identifier, record["evidence_url"],
                    {"incoming": payload, "candidate_person_ids": candidates}, observed.date(),
                )

    cursor.execute("""
        INSERT INTO directory_source_records
            (source_key, record_kind, external_id, record_id, evidence_url, observed_at, observed_payload)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (source_key, record_kind, external_id) DO UPDATE
        SET evidence_url = EXCLUDED.evidence_url,
            observed_at = EXCLUDED.observed_at,
            observed_payload = EXCLUDED.observed_payload
    """, (*key, identifier, record["evidence_url"], observed, Jsonb(payload)))
    return identifier, created


def _canonical_values(cursor, group, record, bindings):
    if group == "organizations":
        return {"id": _resolve_organization(cursor, record["path"])}
    if group == "people":
        return {field: record[field] for field in ("first_name", "last_name")}
    if group == "positions":
        return {
            "organization_id": bindings["organizations"][record["organization"]],
            "title": record["title"],
            "is_public": record["is_public"],
        }

    values = {
        "position_id": bindings["positions"][record["position"]],
        "is_public": record["is_public"],
        "start_date": date.fromisoformat(record["start_date"]) if record["start_date"] else None,
        "end_date": date.fromisoformat(record["end_date"]) if record["end_date"] else None,
    }
    if group == "appointments":
        values["person_id"] = bindings["people"][record["person"]]
    else:
        values["supervisor_position_id"] = bindings["positions"][record["supervisor"]]
        values["reporting_context"] = record["reporting_context"]
    return values


def _resolve_organization(cursor, path):
    cursor.execute("""
        SELECT id FROM organizations WHERE directory_path = %s AND parent_id IS NULL AND is_active IS TRUE
    """, (CHART_ROOT_PATH,))
    root = cursor.fetchone()
    if root is None:
        raise SnapshotError("Initialize the UC organization chart before applying a snapshot")
    identifier = root["id"]
    for slug in path:
        cursor.execute("""
            SELECT id FROM organizations WHERE parent_id = %s AND slug = %s AND is_active IS TRUE
        """, (identifier, slug))
        row = cursor.fetchone()
        if row is None:
            raise SnapshotError(f"Active chart organization not found at {' / '.join(path)}")
        identifier = row["id"]
    return identifier


def _read_record(cursor, table, fields):
    conditions = sql.SQL(" AND ").join(
        sql.SQL("{} IS NOT DISTINCT FROM %s").format(sql.Identifier(column))
        for column in fields
    )
    cursor.execute(
        sql.SQL("SELECT * FROM {} WHERE {}").format(sql.Identifier(table), conditions),
        tuple(fields.values()),
    )
    return cursor.fetchone()


def _matches(saved, incoming):
    return all(saved[field] == value for field, value in incoming.items())


def _insert_record(cursor, group, table, values):
    if group == "reporting":
        _check_reporting_cycle(cursor, values)

    cursor.execute(
        sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT DO NOTHING RETURNING id").format(
            sql.Identifier(table),
            sql.SQL(", ").join(map(sql.Identifier, values)),
            sql.SQL(", ").join(sql.Placeholder() for _ in values),
        ),
        tuple(values.values()),
    )
    row = cursor.fetchone()
    if row is not None:
        return row["id"], True

    identity = {field: values[field] for field in IDENTITY_FIELDS.get(group, ())}
    existing = _read_record(cursor, table, identity) if identity else None
    if existing is None or not _matches(existing, values):
        raise _CanonicalConflict(f"The new {ENTITIES[group][0]} conflicts with a canonical record")
    return existing["id"], False


def _check_reporting_cycle(cursor, line):
    cursor.execute("""
        WITH RECURSIVE chain (position_id, effective) AS (
            VALUES (%s::integer, daterange(%s::date, %s::date, '[]'))
            UNION
            SELECT reporting.supervisor_position_id, chain.effective * dates.effective
            FROM chain
            JOIN directory_reporting_lines reporting ON reporting.position_id = chain.position_id
            CROSS JOIN LATERAL (
                SELECT daterange(reporting.start_date, reporting.end_date, '[]') AS effective
            ) dates
            WHERE chain.effective && dates.effective
        )
        SELECT 1 FROM chain WHERE position_id = %s LIMIT 1
    """, (line["supervisor_position_id"], line["start_date"], line["end_date"], line["position_id"]))
    if cursor.fetchone() is not None:
        raise SnapshotError("A source reporting line would create a cycle in the directory")
