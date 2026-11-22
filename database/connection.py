"""Database connection for Neon PostgreSQL."""

import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

load_dotenv()


@contextmanager
def get_connection():
    """Get database connection."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise psycopg.OperationalError("DATABASE_URL is required")
    with psycopg.connect(database_url, connect_timeout=5) as conn:
        yield conn


@contextmanager
def get_cursor(row_factory=dict_row):
    """Get database cursor with dict rows."""
    with get_connection() as conn:
        with conn.cursor(row_factory=row_factory) as cur:
            yield cur


# Legacy compatibility
class DatabaseConnection:
    def __init__(self, connection=None):
        self.connection = connection

    def get_cursor(self, row_factory=dict_row):
        if self.connection is not None:
            return self.connection.cursor(row_factory=row_factory)
        return get_cursor(row_factory)

    @contextmanager
    def transaction(self):
        if self.connection is not None:
            with self.connection.transaction():
                yield self
            return
        with get_connection() as connection:
            yield DatabaseConnection(connection)


def get_db_connection():
    return DatabaseConnection()


def close_db():
    pass
