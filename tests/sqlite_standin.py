"""
TEST-ONLY database stand-in.

The SecureDoc AI application uses MySQL (see database.py / schema.sql).
This module exists ONLY so the automated tests and the offline demo can
exercise the Flask API in an environment where no MySQL server is available.

It mimics the tiny subset of the PyMySQL connection API that database.py
uses (cursor/execute/executemany/fetchone/fetchall/lastrowid/commit/
rollback/close, %s placeholders, dict rows) on top of SQLite.

It is never imported by app.py or database.py. Results obtained with it do
NOT prove MySQL-specific behaviour (ENUM, ON UPDATE CURRENT_TIMESTAMP,
InnoDB foreign keys). Run the app against real MySQL to verify those.
"""
import sqlite3

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    original_filename TEXT NOT NULL,
    stored_filename TEXT NOT NULL UNIQUE,
    file_type TEXT NOT NULL CHECK (file_type IN ('pdf','txt')),
    file_size_bytes INTEGER NOT NULL,
    page_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'uploaded' CHECK (status IN ('uploaded','detected','masked','no_text','failed')),
    total_pii INTEGER NOT NULL DEFAULT 0,
    mobile_count INTEGER NOT NULL DEFAULT 0,
    email_count INTEGER NOT NULL DEFAULT 0,
    aadhaar_count INTEGER NOT NULL DEFAULT 0,
    pan_count INTEGER NOT NULL DEFAULT 0,
    pin_count INTEGER NOT NULL DEFAULT 0,
    dob_count INTEGER NOT NULL DEFAULT 0,
    masked_filename TEXT NULL,
    error_message TEXT NULL,
    uploaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    processed_at TIMESTAMP NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS detection_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    category TEXT NOT NULL CHECK (category IN ('MOBILE','EMAIL','AADHAAR','PAN','PIN','DOB')),
    start_offset INTEGER NOT NULL,
    end_offset INTEGER NOT NULL,
    masked_value TEXT NOT NULL,
    confidence TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class _Cursor:
    def __init__(self, conn):
        self._cur = conn.cursor()

    @staticmethod
    def _q(sql):
        return sql.replace("%s", "?")

    def execute(self, sql, params=()):
        self._cur.execute(self._q(sql), tuple(params))
        return self._cur.rowcount

    def executemany(self, sql, seq):
        self._cur.executemany(self._q(sql), [tuple(p) for p in seq])

    @property
    def lastrowid(self):
        return self._cur.lastrowid

    def fetchone(self):
        row = self._cur.fetchone()
        return dict(row) if row else None

    def fetchall(self):
        return [dict(r) for r in self._cur.fetchall()]


class _Conn:
    def __init__(self, path):
        self._c = sqlite3.connect(path)
        self._c.row_factory = sqlite3.Row
        self._c.execute("PRAGMA foreign_keys = ON")

    def cursor(self):
        return _Cursor(self._c)

    def commit(self):
        self._c.commit()

    def rollback(self):
        self._c.rollback()

    def close(self):
        self._c.close()


def make_factory(path):
    """Create the schema in `path` and return a connection factory."""
    c = sqlite3.connect(path)
    c.executescript(SQLITE_SCHEMA)
    c.close()
    return lambda: _Conn(path)
