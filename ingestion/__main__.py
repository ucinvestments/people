"""Validate or apply a reviewed UC directory source snapshot."""

import argparse

from .snapshot import RECORD_FIELDS, SnapshotError, load_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", help="Path to the normalized JSON snapshot")
    parser.add_argument("--apply", action="store_true", help="Write the snapshot to DATABASE_URL")
    args = parser.parse_args()

    try:
        snapshot = load_snapshot(args.snapshot)
        if args.apply:
            if not snapshot["complete"]:
                raise SnapshotError("A partial snapshot cannot be applied")
            from psycopg import Error

            from .postgres import apply_snapshot

            try:
                result = apply_snapshot(snapshot)
            except Error as exc:
                parser.exit(1, f"Database import did not finish ({type(exc).__name__}).\n")
            print(f"Applied {snapshot['source']}: {result.created} created, {result.reused} reused.")
        else:
            counts = ", ".join(f"{len(snapshot[group])} {group}" for group in RECORD_FIELDS)
            completion = "complete" if snapshot["complete"] else "partial"
            print(f"Validated {snapshot['source']} ({completion}): {counts}.")
    except SnapshotError as exc:
        parser.exit(1, f"Snapshot rejected: {exc}\n")


if __name__ == "__main__":
    main()
