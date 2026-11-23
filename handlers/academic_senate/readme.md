https://senate.universityofcalifornia.edu/committees/index.html

## Academic Council leadership snapshot

Generate an offline-review snapshot of the two elected systemwide leadership appointments.

```bash
python -m handlers.academic_senate.directory_snapshot > academic-council.json
python -m ingestion academic-council.json
```

Database setup creates the Academic Senate chart branch. Review the snapshot before applying it to that branch. The adapter maps the contact roster’s academic year to the published September 1 through August 31 leadership term. Person keys use a one-way digest of the institutional contact link. Snapshot fields are limited to names, appointments, dates, and evidence links. Staff, divisional officers, and reporting relationships require separate coverage.

[Academic Senate roster](https://senate.universityofcalifornia.edu/contact-us/index.html) · [Leadership term agreement](https://senate.universityofcalifornia.edu/_files/resources/documents/mou-compensation-2024.pdf)
