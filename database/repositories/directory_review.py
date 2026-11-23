"""Persist and retrieve editor-only directory source review items."""

from psycopg.types.json import Jsonb

PAGE_SIZE = 25


def record_issue(cursor, source, kind, key, issue, canonical_id, evidence_url, details, observed):
    details = Jsonb(details)
    key_fields = (source, kind, key, issue)
    cursor.execute("""
        INSERT INTO directory_review_items AS existing (
            source_key, record_kind, external_id, issue, canonical_id, evidence_url,
            details, observed_on
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (source_key, record_kind, external_id, issue) DO UPDATE
        SET canonical_id = EXCLUDED.canonical_id,
            evidence_url = EXCLUDED.evidence_url,
            details = EXCLUDED.details,
            observed_on = EXCLUDED.observed_on,
            status = 'open',
            revision = existing.revision + 1,
            acknowledged_at = NULL
        WHERE EXCLUDED.observed_on >= existing.observed_on
          AND (existing.status = 'cleared'
           OR (existing.canonical_id, existing.evidence_url, existing.details)
                IS DISTINCT FROM (EXCLUDED.canonical_id, EXCLUDED.evidence_url, EXCLUDED.details)
          )
    """, (*key_fields, canonical_id, evidence_url, details, observed))
    if cursor.rowcount == 0:
        cursor.execute("""
            UPDATE directory_review_items
            SET observed_on = %s
            WHERE (source_key, record_kind, external_id, issue) = (%s, %s, %s, %s)
              AND observed_on < %s
        """, (observed, *key_fields, observed))


def duplicate_person_ids(cursor, source, first_name, last_name):
    cursor.execute("""
        SELECT person.id
        FROM people AS person
        WHERE lower(regexp_replace(btrim(coalesce(person.first_name, '') || ' ' ||
                  coalesce(person.last_name, '')), '[[:space:]]+', ' ', 'g'))
            = lower(regexp_replace(btrim(coalesce(%s, '') || ' ' ||
                  coalesce(%s, '')), '[[:space:]]+', ' ', 'g'))
        AND EXISTS (
            SELECT 1
            FROM directory_source_records AS source
            WHERE source.record_kind = 'person' AND source.record_id = person.id
              AND source.source_key <> %s
        )
        ORDER BY person.id
        LIMIT 25
    """, (first_name, last_name, source))
    return [row["id"] for row in cursor.fetchall()]


def track_missing_appointments(cursor, source, keys, observed):
    cursor.execute("""
        SELECT external_id, record_id, evidence_url, observed_payload
        FROM directory_source_records
        WHERE source_key = %s AND record_kind = 'appointment'
          AND NOT (external_id = ANY(%s))
    """, (source, keys))
    for record in cursor.fetchall():
        record_issue(
            cursor, source, "appointment", record["external_id"], "missing_appointment",
            record["record_id"], record["evidence_url"],
            {"previous": record["observed_payload"]}, observed,
        )
    clear_issues(cursor, source, "appointment", "missing_appointment", keys, observed)


def clear_issues(cursor, source, kind, issue, keys, observed):
    cursor.execute("""
        UPDATE directory_review_items
        SET status = 'cleared'
        WHERE source_key = %s AND record_kind = %s AND issue = %s
          AND status <> 'cleared' AND external_id = ANY(%s) AND observed_on <= %s
    """, (source, kind, issue, keys, observed))


def open_items(db, offset):
    with db.get_cursor() as cursor:
        cursor.execute("""
            SELECT id, source_key, record_kind, external_id, issue, canonical_id,
                evidence_url, details, observed_on::text, revision
            FROM directory_review_items
            WHERE status = 'open'
            ORDER BY id
            LIMIT %s OFFSET %s
        """, (PAGE_SIZE + 1, offset))
        items = cursor.fetchall()
    return {
        "items": items[:PAGE_SIZE],
        "next_offset": offset + PAGE_SIZE if len(items) > PAGE_SIZE else None,
    }


def acknowledge(db, item_id, revision):
    with db.get_cursor() as cursor:
        cursor.execute("""
            UPDATE directory_review_items
            SET status = 'acknowledged',
                acknowledged_at = coalesce(acknowledged_at, CURRENT_TIMESTAMP)
            WHERE id = %s AND revision = %s AND status IN ('open', 'acknowledged')
            RETURNING id, revision, status
        """, (item_id, revision))
        return cursor.fetchone()
