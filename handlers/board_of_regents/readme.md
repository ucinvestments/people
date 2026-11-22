https://regents.universityofcalifornia.edu/about/members-and-advisors/
https://regents.universityofcalifornia.edu/about/officers.html
https://regents.universityofcalifornia.edu/about/committees.html

## Appointed Regents directory snapshot

Run from the repository root with the Python dependencies installed.

```sh
python -m handlers.board_of_regents.directory_snapshot > /tmp/uc-appointed-regents.json
python -m ingestion /tmp/uc-appointed-regents.json
```

The adapter reads the governor-appointed cohort, anchors its position to the seeded `regents` chart node, and uses biography URL slugs as stable person and appointment keys. It preserves published display names and records the latest precise term expiry. The effective start remains empty where the source provides only a reappointment date or year. A valid snapshot covers the listed governor appointments. Ex officio and student Regents, designates, faculty representatives, advisors, officer and committee roles, and reporting relationships require separate sourcing.

Review the generated snapshot before importing it to an initialized database with `python -m ingestion /tmp/uc-appointed-regents.json --apply`. Store the retrieved roster outside the repository. Each refresh preserves canonical edits and surfaces changed term values for review.
