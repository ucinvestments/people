# UC directory source snapshots

See [scheduled directory refresh checks](refresh.md) for cadence, staging, and freshness monitoring.

A source adapter produces a JSON snapshot. An operator can validate it offline before applying it to an initialized directory database. The test fixture contains synthetic people and roles anchored to the seeded chart. Use it with a disposable database.

```sh
python -m ingestion tests/fixtures/ingestion/uc_investments_demo.json
python -m ingestion tests/fixtures/ingestion/uc_investments_demo.json --apply
```

The first command checks the format and graph and prints record counts. Explicit `--apply` requires `DATABASE_URL` and the directory migration. It resolves organization anchors and writes a complete snapshot in one transaction. A partial snapshot can be validated offline. An invalid anchor, stale snapshot, source conflict, or new reporting cycle rolls back the whole import.

## Version 1 format

Every snapshot contains the following fields.

| Field | Value |
| --- | --- |
| `version` | `1` |
| `source` | A stable key for the producer and its scope |
| `observed_on` | The observation date as `YYYY-MM-DD` |
| `complete` | Whether all expected records for the declared source were retrieved and reconciled |
| `synthetic` | Whether the snapshot contains demonstration data |
| `organizations`, `people`, `positions`, `appointments`, `reporting` | Arrays of the records below, including empty arrays where applicable |

Every record contains a `key` unique within its array and an authoritative `evidence_url` using HTTPS. Source and record keys use 1 to 128 letters, digits, dots, underscores, colons, or hyphens and start with a letter or digit. Maintain keys across refreshes. Use source identifiers when provided and maintain a reviewed mapping for sources that lack them.

| Record | Additional properties |
| --- | --- |
| Organization | `path`, an array of exact child slugs from the UC chart root. An empty path identifies the root. |
| Person | `first_name`, `last_name`. Either can be `null` when the other is present. |
| Position | `organization` (organization key), `title`, `is_public` |
| Appointment | `person` (person key), `position` (position key), `is_public`, optional `start_date` and `end_date` |
| Reporting line | `position` (subordinate position key), `supervisor` (supervising position key), `is_public`, optional `start_date`, `end_date`, and `reporting_context` |

Dates use inclusive bounds and accept `null` for unknown bounds. References use keys in the same snapshot. A public appointment or reporting line requires public positions. Supply a reporting line only when the source establishes it.

## Refresh semantics

Applying the same source keys again preserves canonical IDs and operator edits. A record with changed source values requires review unless the canonical record already agrees with those values. The updated observation and evidence are recorded only after the whole import succeeds. Missing keys leave previously imported records intact. Ending appointments, withdrawing publication, and reconciling identities across sources require reviewed canonical changes. Assigning one person key to multiple appointments links all appointments to the same profile.

## Source review

Directory admins can open **Review source changes** from the directory home and authenticate with their admin key. The queue captures conflicting source values, appointments missing from a complete snapshot, and possible person duplicates based on a normalized name match with previously imported people from another source. Name matches require verification before merging.

A conflicting snapshot rolls back its directory writes and records the first blocking change. Missing source appointments remain in the directory until an editor decides how to handle them. Possible duplicate records retain their individual person IDs. Acknowledging an item removes it from the open queue while preserving the published record and the acknowledgement timestamp. Review changes to an appointment through the appointment editor. An item can reopen when its source values or evidence change.

The queue is also available through `GET /api/directory/reviews` with the admin key as a bearer token. Submit `PUT /api/directory/reviews/{id}` with the same authentication and a JSON body containing the item's current `revision` to acknowledge it. See the [source inventory](sources.md) for rollout dependencies.
