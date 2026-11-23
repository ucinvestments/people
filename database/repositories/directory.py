"""Read the public directory and update canonical appointments."""

from psycopg.types.json import Jsonb

from database.organization_chart import CHART_ROOT_PATH

PAGE_SIZE = 25

PUBLIC_ORGANIZATIONS = """
    WITH RECURSIVE public_organizations(id) AS (
        SELECT id FROM organizations WHERE directory_path = %(root_path)s AND is_active
        UNION
        SELECT child.id FROM organizations child
        JOIN public_organizations parent ON parent.id = child.parent_id
        WHERE child.is_active
    )
"""

# The person query uses this twice. Inlining keeps both lookups selective.
PUBLIC_APPOINTMENTS = PUBLIC_ORGANIZATIONS + """
    , public_appointments AS NOT MATERIALIZED (
        SELECT a.id, a.person_id, a.position_id, a.start_date, a.end_date,
            p.organization_id, p.title,
            trim(concat_ws(' ', coalesce(nullif(person.preferred_name, ''), person.first_name),
                person.last_name)) AS person_name,
            (a.start_date IS NULL OR a.start_date <= CURRENT_DATE)
                AND (a.end_date IS NULL OR a.end_date >= CURRENT_DATE) AS current
        FROM directory_appointments a
        JOIN people person ON person.id = a.person_id AND person.is_active
        JOIN directory_positions p ON p.id = a.position_id AND p.is_public
        JOIN public_organizations o ON o.id = p.organization_id
        WHERE a.is_public
    )
"""


def _organization(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "type": row["chart_type"],
    }


def _page(rows, offset):
    next_offset = offset + PAGE_SIZE if len(rows) > PAGE_SIZE else None
    return rows[:PAGE_SIZE], next_offset


def _dates(row):
    start_date, end_date = row["start_date"], row["end_date"]
    return {
        "start_date": start_date.isoformat() if start_date else None,
        "end_date": end_date.isoformat() if end_date else None,
        "current": row["current"],
    }


def read_organization(db, organization_id, child_offset, roster_offset):
    params = {
        "root_path": CHART_ROOT_PATH,
        "id": organization_id,
        "size": PAGE_SIZE + 1,
        "child_offset": child_offset,
        "roster_offset": roster_offset,
    }
    with db.get_cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cursor.execute(PUBLIC_ORGANIZATIONS + """
            SELECT o.id, o.name, o.description, o.chart_type
            FROM public_organizations public JOIN organizations o USING (id)
            WHERE o.id = %(id)s OR (%(id)s::integer IS NULL AND o.directory_path = %(root_path)s)
        """, params)
        organization = cursor.fetchone()
        if organization is None:
            return None

        params["id"] = organization["id"]
        cursor.execute("""
            SELECT id, name, description, chart_type
            FROM organizations
            WHERE parent_id = %(id)s AND is_active
            ORDER BY lower(name), id
            LIMIT %(size)s OFFSET %(child_offset)s
        """, params)
        children, next_child_offset = _page(cursor.fetchall(), child_offset)

        cursor.execute(PUBLIC_APPOINTMENTS + """
            SELECT id, person_id, person_name, position_id, title, start_date, end_date, current
            FROM public_appointments
            WHERE organization_id = %(id)s AND current
            ORDER BY lower(person_name), person_id, lower(title), id
            LIMIT %(size)s OFFSET %(roster_offset)s
        """, params)
        roster, next_roster_offset = _page(cursor.fetchall(), roster_offset)

    return {
        "organization": _organization(organization),
        "children": [_organization(row) for row in children],
        "roster": [
            {
                "id": row["id"],
                "person": {"id": row["person_id"], "name": row["person_name"]},
                "position": {"id": row["position_id"], "title": row["title"]},
                **_dates(row),
            }
            for row in roster
        ],
        "next_child_offset": next_child_offset,
        "next_roster_offset": next_roster_offset,
    }


def read_person(db, person_id):
    with db.get_cursor() as cursor:
        cursor.execute(PUBLIC_APPOINTMENTS + """
            SELECT a.*, org.name AS organization_name,
                supervisor.id AS supervisor_id, supervisor.title AS supervisor_title,
                superior_org.id AS supervisor_org_id, superior_org.name AS supervisor_org_name,
                (
                    SELECT jsonb_agg(occupants.person ORDER BY occupants.name, occupants.id)
                    FROM (
                        SELECT DISTINCT member.person_id AS id, member.person_name AS name,
                            jsonb_build_object('id', member.person_id, 'name', member.person_name) AS person
                        FROM public_appointments member
                        WHERE member.position_id = supervisor.id
                            AND (member.start_date IS NULL OR member.start_date <= timeline.as_of)
                            AND (member.end_date IS NULL OR member.end_date >= timeline.as_of)
                    ) occupants
                ) AS supervisor_people
            FROM public_appointments a
            JOIN organizations org ON org.id = a.organization_id
            CROSS JOIN LATERAL (
                SELECT least(greatest(CURRENT_DATE, a.start_date), a.end_date) AS as_of
            ) timeline
            LEFT JOIN LATERAL (
                SELECT min(line.supervisor_position_id) AS position_id
                FROM directory_reporting_lines line
                JOIN directory_positions target
                    ON target.id = line.supervisor_position_id AND target.is_public
                JOIN public_organizations public ON public.id = target.organization_id
                WHERE line.position_id = a.position_id AND line.is_public
                    AND (line.start_date IS NULL OR line.start_date <= timeline.as_of)
                    AND (line.end_date IS NULL OR line.end_date >= timeline.as_of)
                HAVING count(DISTINCT line.supervisor_position_id) = 1
            ) reporting ON TRUE
            LEFT JOIN directory_positions supervisor ON supervisor.id = reporting.position_id
            LEFT JOIN organizations superior_org ON superior_org.id = supervisor.organization_id
            WHERE a.person_id = %(id)s
            ORDER BY a.current DESC, a.start_date DESC NULLS LAST, a.id
        """, {"root_path": CHART_ROOT_PATH, "id": person_id})
        rows = cursor.fetchall()

    if not rows:
        return None

    appointments = []
    for row in rows:
        supervisor = None
        if row["supervisor_id"] is not None:
            supervisor = {
                "position": {"id": row["supervisor_id"], "title": row["supervisor_title"]},
                "organization": {"id": row["supervisor_org_id"], "name": row["supervisor_org_name"]},
                "people": row["supervisor_people"] or [],
            }
        appointments.append({
            "id": row["id"],
            "organization": {"id": row["organization_id"], "name": row["organization_name"]},
            "position": {"id": row["position_id"], "title": row["title"]},
            "supervisor": supervisor,
            **_dates(row),
        })
    return {"person": {"id": person_id, "name": rows[0]["person_name"]}, "appointments": appointments}


def search_directory(db, query, offset):
    with db.get_cursor() as cursor:
        cursor.execute(PUBLIC_APPOINTMENTS + """
            , matches AS (
                SELECT 'organization' AS kind, o.id, o.name
                FROM public_organizations public JOIN organizations o USING (id)
                WHERE strpos(lower(o.name), lower(%(query)s)) > 0
                UNION ALL
                SELECT DISTINCT 'person' AS kind, person_id AS id, person_name AS name
                FROM public_appointments
                WHERE strpos(lower(person_name), lower(%(query)s)) > 0
                    OR (current AND strpos(lower(title), lower(%(query)s)) > 0)
            )
            SELECT kind, id, name FROM matches
            ORDER BY lower(name), kind, id
            LIMIT %(size)s OFFSET %(offset)s
        """, {"root_path": CHART_ROOT_PATH, "query": query, "size": PAGE_SIZE + 1, "offset": offset})
        rows, next_offset = _page(cursor.fetchall(), offset)
    return {"results": rows, "next_offset": next_offset}


class OutsideOrganizationScope(Exception):
    """The target position is unavailable to this editor."""


def _record_appointment_edit(cursor, record, actor, action, previous=None):
    cursor.execute("""
        INSERT INTO directory_appointment_audit
            (appointment_id, editor_name, action, previous_state, new_state)
        VALUES (%s, %s, %s, %s, %s)
    """, (record["id"], actor, action, Jsonb(previous) if previous else None, Jsonb(record["state"])))


def create_appointment(db, person_id, position_id, start_date, end_date, is_public, *, actor, organization_ids):
    with db.get_cursor() as cursor:
        if organization_ids is not None:
            cursor.execute("""
                SELECT organization_id FROM directory_positions WHERE id = %s FOR SHARE
            """, (position_id,))
            position = cursor.fetchone()
            if position is None or position["organization_id"] not in organization_ids:
                raise OutsideOrganizationScope()
        cursor.execute("""
            INSERT INTO directory_appointments
                (person_id, position_id, start_date, end_date, is_public, editor_updated_at)
            VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (person_id, position_id, coalesce(start_date, '-infinity'::date)) DO NOTHING
            RETURNING id, to_jsonb(directory_appointments) AS state
        """, (person_id, position_id, start_date, end_date, is_public))
        record = cursor.fetchone()
        if record is not None:
            _record_appointment_edit(cursor, record, actor, "create")
    return record["id"] if record else None


def update_appointment(db, appointment_id, changes, *, actor, organization_ids):
    with db.get_cursor() as cursor:
        cursor.execute("""
            SELECT to_jsonb(appointment) AS state, position.organization_id
            FROM directory_appointments appointment
            JOIN directory_positions position ON position.id = appointment.position_id
            WHERE appointment.id = %s
            FOR UPDATE OF appointment FOR SHARE OF position
        """, (appointment_id,))
        previous = cursor.fetchone()
        if previous is None or (
            organization_ids is not None and previous["organization_id"] not in organization_ids
        ):
            return None
        cursor.execute("""
            UPDATE directory_appointments
            SET end_date = CASE WHEN %(set_end_date)s THEN %(end_date)s ELSE end_date END,
                is_public = coalesce(%(is_public)s, is_public),
                editor_updated_at = CURRENT_TIMESTAMP
            WHERE id = %(id)s
            RETURNING id, to_jsonb(directory_appointments) AS state
        """, {
            "set_end_date": "end_date" in changes,
            "end_date": changes.get("end_date"),
            "is_public": changes.get("is_public"),
            "id": appointment_id,
        })
        record = cursor.fetchone()
        _record_appointment_edit(cursor, record, actor, "update", previous["state"])
    return record["id"] if record else None
