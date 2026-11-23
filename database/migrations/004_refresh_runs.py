"""Record source refresh attempts without storing personnel content."""


def up(db_connection):
    with db_connection.get_cursor() as cursor:
        cursor.execute("""
            CREATE TABLE directory_refresh_runs (
                id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                source_key VARCHAR(128) NOT NULL,
                finished_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
                outcome TEXT NOT NULL,
                observed_on DATE,
                appointment_count INTEGER CHECK (appointment_count >= 0),
                failure_code TEXT,
                CHECK (
                    (outcome = 'validated' AND observed_on IS NOT NULL
                        AND appointment_count IS NOT NULL AND failure_code IS NULL)
                    OR
                    (outcome = 'failed' AND observed_on IS NULL
                        AND appointment_count IS NULL AND failure_code IN (
                            'fetch_failed', 'invalid_snapshot', 'stage_failed', 'unexpected_error'
                        ) AND failure_code IS NOT NULL)
                )
            );
            CREATE INDEX directory_refresh_runs_by_source
                ON directory_refresh_runs (source_key, id DESC);
        """)


def down(db_connection):
    with db_connection.get_cursor() as cursor:
        cursor.execute("DROP TABLE directory_refresh_runs")
