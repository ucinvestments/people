# Scheduled directory refresh checks

The refresh command fetches the official UC Investments staff listing, appointed Regents roster, and Academic Council leadership roster. It validates only sources that are due and records each attempted result in PostgreSQL. Applying a snapshot remains a separate operator action.

## Run and review

From the repository root, use a configured database with the refresh migration applied:

```sh
python database/setup.py setup
python -m ingestion.refresh run --stage-dir /absolute/private/uc-refresh
python -m ingestion.refresh status
```

Without `--stage-dir`, the command validates the source and records the attempt without saving a file. With staging, it writes a new private JSON file and prints its basename in `staged_file`. Review that exact file before applying it:

```sh
python -m ingestion /absolute/private/uc-refresh/SNAPSHOT.json
python -m ingestion /absolute/private/uc-refresh/SNAPSHOT.json --apply
```

The snapshot importer maintains canonical IDs and rolls back conflicts. Keep the staging directory private and remove reviewed or superseded snapshots according to your retention needs.

By default each source gets one attempt every 24 hours. Supply a JSON config to override hours independently:

```json
{
  "uc-investments-staff-listing": 24,
  "uc-regents-appointed": 48
}
```

```sh
python -m ingestion.refresh --config /absolute/private/uc-refresh-cadence.json run --stage-dir /absolute/private/uc-refresh
python -m ingestion.refresh --config /absolute/private/uc-refresh-cadence.json status
```

For a deliberate retry, add `--force` after `run`. Add `--source uc-regents-appointed` after either subcommand to select one source. When another worker holds the source lock, the command reports `busy` and waits for a future invocation.

## Schedule the checks

After running database setup, start the Compose worker to check sources every 15 minutes. Each due source stages its snapshot in the worker's private persistent volume.

```sh
docker compose --profile refresh up -d directory-refresh
docker compose logs --tail 20 directory-refresh
docker compose exec directory-refresh python -m ingestion.refresh status
```

Review staged files under `/app/refresh-stage` inside the worker. Use `docker compose cp directory-refresh:/app/refresh-stage/SNAPSHOT.json ./SNAPSHOT.json` to save an exact file for review and apply.

For example, add an entry like this to the operator's crontab. Replace the paths with the deployment's checkout, Python environment, and private staging directory. The app loads `DATABASE_URL` the same way it does for the other ingestion commands.

```cron
*/15 * * * * cd /absolute/path/to/UC-Organisations && /absolute/path/to/venv/bin/python -m ingestion.refresh run --stage-dir /absolute/private/uc-refresh >> /absolute/private/uc-refresh.log 2>&1
```

The cron interval controls how often the worker checks for due sources. Each source's cadence controls how often it fetches. The worker prints one JSON line per source and exits with status 1 if any attempt fails. Configure the scheduler to surface nonzero exits and retain the output. The recorded failure code identifies the stage without including roster fields, database URLs, or raw exceptions.

`status` reports the last attempt, last successful validation, next due time, and latest observation applied to the directory. Publication is marked `missing` before the first apply and `stale` once its UTC observation date is older than the configured cadence. The source provides day-level observation dates, so this check uses whole calendar days. A newer validated observation is flagged as unapplied while review is pending. Failed attempts leave the last applied records intact.
