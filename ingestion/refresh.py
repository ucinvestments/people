"""Validate due directory sources and report refresh history."""

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests
from psycopg import Error
from psycopg.rows import dict_row

from database.connection import get_connection
from handlers.academic_senate.directory_snapshot import fetch_snapshot as fetch_senate
from handlers.board_of_regents.directory_snapshot import fetch_snapshot as fetch_regents
from handlers.ucop.uc_investments.staff_snapshot import fetch_snapshot as fetch_investments

from .snapshot import SnapshotError, validate_snapshot


SOURCES = {
    "uc-investments-staff-listing": fetch_investments,
    "uc-regents-appointed": fetch_regents,
    "uc-academic-council-leadership": fetch_senate,
}
DEFAULT_INTERVAL_HOURS = 24


def stage_snapshot(snapshot, stage_dir):
    """Write a new, private snapshot file and publish its name after the write."""
    stage_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=stage_dir,
        prefix=f"{snapshot['source']}-{snapshot['observed_on']}-",
        suffix=".part", delete=False,
    ) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(snapshot, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.close()
            final = temporary.with_suffix(".json")
            temporary.rename(final)
        finally:
            temporary.unlink(missing_ok=True)
    return final


def run_source(source, interval, stage_dir=None, force=False):
    """Validate one source if it is due and write a sanitized outcome."""
    with get_connection() as connection, connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("""
            SELECT pg_try_advisory_xact_lock(hashtext('directory-refresh'), hashtext(%s)) AS acquired
        """, (source,))
        if not cursor.fetchone()["acquired"]:
            return {"source": source, "outcome": "busy"}

        cursor.execute("""
            SELECT finished_at FROM directory_refresh_runs WHERE source_key = %s
            ORDER BY id DESC LIMIT 1
        """, (source,))
        previous = cursor.fetchone()
        if previous and not force:
            next_due = previous["finished_at"].astimezone(timezone.utc) + interval
            if datetime.now(timezone.utc) < next_due:
                return {"source": source, "outcome": "not_due", "next_due_at": next_due.isoformat()}

        result = _validate_source(source, stage_dir)
        cursor.execute("""
            INSERT INTO directory_refresh_runs
                (source_key, outcome, observed_on, appointment_count, failure_code)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            source, result["outcome"], result.get("observed_on"),
            result.get("appointment_count"), result.get("failure_code"),
        ))
        return result


def _validate_source(source, stage_dir):
    try:
        snapshot = validate_snapshot(SOURCES[source]())
        if snapshot["source"] != source or not snapshot["complete"] or snapshot["synthetic"]:
            raise SnapshotError("Expected a complete, live snapshot for this source")
    except requests.RequestException:
        failure_code = "fetch_failed"
    except ValueError:
        failure_code = "invalid_snapshot"
    except Exception:
        failure_code = "unexpected_error"
    else:
        result = {
            "source": source, "outcome": "validated", "observed_on": snapshot["observed_on"],
            "appointment_count": len(snapshot["appointments"]),
        }
        if stage_dir is None:
            return result
        try:
            result["staged_file"] = stage_snapshot(snapshot, stage_dir).name
            return result
        except OSError:
            failure_code = "stage_failed"
    return {"source": source, "outcome": "failed", "failure_code": failure_code}


def read_status(source, interval):
    """Separate the last validation from the last snapshot applied to the directory."""
    with get_connection() as connection, connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("""
            WITH last_attempt AS (
                SELECT finished_at, outcome, failure_code FROM directory_refresh_runs
                WHERE source_key = %(source)s ORDER BY id DESC LIMIT 1
            ), last_validation AS (
                SELECT finished_at, observed_on FROM directory_refresh_runs
                WHERE source_key = %(source)s AND outcome = 'validated' ORDER BY id DESC LIMIT 1
            )
            SELECT
                (SELECT finished_at FROM last_attempt) AS last_attempt_at,
                (SELECT outcome FROM last_attempt) AS last_outcome,
                (SELECT failure_code FROM last_attempt) AS last_failure,
                (SELECT finished_at FROM last_validation) AS last_validated_at,
                (SELECT observed_on FROM last_validation) AS last_validated_observation,
                (SELECT (MAX(observed_at) AT TIME ZONE 'UTC')::date
                    FROM directory_source_records WHERE source_key = %(source)s)
                    AS latest_applied_observation
        """, {"source": source})
        status = cursor.fetchone()

    attempted = status["last_attempt_at"]
    applied = status["latest_applied_observation"]
    validated = status["last_validated_observation"]
    status["source"] = source
    status["next_due_at"] = attempted.astimezone(timezone.utc) + interval if attempted else None
    status["unapplied_observation"] = bool(validated and (not applied or validated > applied))
    if applied is None:
        status["publication_status"] = "missing"
    else:
        age = datetime.now(timezone.utc).date() - applied
        status["publication_status"] = "stale" if age > interval else "current"
    return status


def _read_intervals(path):
    intervals = dict.fromkeys(SOURCES, timedelta(hours=DEFAULT_INTERVAL_HOURS))
    if path is None:
        return intervals
    try:
        configured = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(configured, dict):
            raise ValueError
        for source, hours in configured.items():
            if source not in SOURCES or type(hours) is not int or hours <= 0:
                raise ValueError
            intervals[source] = timedelta(hours=hours)
    except (OSError, ValueError, OverflowError) as error:
        raise ValueError("Config must map registered source keys to positive integer hours.") from error
    return intervals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="JSON map of source keys to cadence in hours")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Fetch and validate sources that are due")
    run.add_argument("--stage-dir", type=Path, help="Save validated snapshots for operator review")
    run.add_argument("--force", action="store_true", help="Run even if the cadence has not elapsed")
    status = commands.add_parser("status", help="Show last attempt and published observation for each source")
    for command in (run, status):
        command.add_argument("--source", choices=SOURCES, action="append", help="Select source, repeat to select several")
    args = parser.parse_args()

    try:
        intervals = _read_intervals(args.config)
    except ValueError as error:
        parser.error(str(error))

    failed = False
    try:
        for source in dict.fromkeys(args.source or SOURCES):
            if args.command == "run":
                result = run_source(source, intervals[source], args.stage_dir, args.force)
                failed = failed or result["outcome"] == "failed"
            else:
                result = read_status(source, intervals[source])
            print(json.dumps(result, default=lambda value: value.isoformat()))
    except Error:
        parser.exit(1, "Refresh database operation failed. Check DATABASE_URL and apply database migrations.\n")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
