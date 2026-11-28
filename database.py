"""
SecureDoc AI - MySQL data-access layer (PyMySQL).

* Every query is parameterised (%s placeholders) - no string-built SQL with
  user input.
* Credentials come from environment variables via config.Config.
* Original sensitive text is never written to the database.

Initialise the schema:   python database.py --init   (or run schema.sql)
"""
import os
import sys
from contextlib import contextmanager

import pandas as pd

from config import Config
from detector import CATEGORIES

try:
    import pymysql
    import pymysql.cursors
except ImportError:  # handled at runtime with a clear message
    pymysql = None


class DatabaseUnavailable(Exception):
    """Raised when MySQL cannot be reached or the driver is missing."""


COUNT_COLUMNS = {c: f"{c.lower()}_count" for c in CATEGORIES}


def _mysql_connect():
    if pymysql is None:
        raise DatabaseUnavailable("PyMySQL is not installed. Run: pip install -r requirements.txt")
    try:
        return pymysql.connect(
            host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
            password=Config.DB_PASSWORD, database=Config.DB_NAME,
            charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor,
            autocommit=False, connect_timeout=5,
        )
    except pymysql.MySQLError as exc:
        # Do not include credentials in the message.
        raise DatabaseUnavailable(f"Cannot connect to MySQL at {Config.DB_HOST}:{Config.DB_PORT} "
                                  f"(database '{Config.DB_NAME}'). Error code: {exc.args[0] if exc.args else 'n/a'}")


# The connection factory can be swapped by the automated test-suite only.
connection_factory = _mysql_connect
# Shown in the UI status pill; the test harness overrides it so screenshots
# taken with the test-only stand-in are never labelled as MySQL.
BACKEND_LABEL = "MySQL"


@contextmanager
def get_cursor(commit=False):
    conn = connection_factory()
    try:
        cur = conn.cursor()
        yield cur
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ping():
    with get_cursor() as cur:
        cur.execute("SELECT 1 AS ok")
        return cur.fetchone() is not None


# ---------------------------------------------------------------- documents
def create_document(original_filename, stored_filename, file_type, size_bytes):
    with get_cursor(commit=True) as cur:
        cur.execute(
            "INSERT INTO documents (original_filename, stored_filename, file_type, file_size_bytes, status) "
            "VALUES (%s, %s, %s, %s, 'uploaded')",
            (original_filename, stored_filename, file_type, size_bytes),
        )
        return cur.lastrowid


def get_document(doc_id):
    with get_cursor() as cur:
        cur.execute("SELECT * FROM documents WHERE id = %s", (doc_id,))
        return cur.fetchone()


def list_documents(limit=200):
    with get_cursor() as cur:
        cur.execute("SELECT * FROM documents ORDER BY uploaded_at DESC, id DESC LIMIT %s", (int(limit),))
        return cur.fetchall()


def save_detections(doc_id, detections, counts, page_count, status):
    """Replace the detection rows for a document and update its counts.

    `detections` must already contain `masked_value`; the original `value`
    is deliberately ignored here.
    """
    with get_cursor(commit=True) as cur:
        cur.execute("DELETE FROM detection_results WHERE document_id = %s", (doc_id,))
        rows = [(doc_id, d["category"], d["start"], d["end"], d["masked_value"][:255], d["confidence"])
                for d in detections]
        if rows:
            cur.executemany(
                "INSERT INTO detection_results (document_id, category, start_offset, end_offset, masked_value, confidence) "
                "VALUES (%s, %s, %s, %s, %s, %s)", rows)
        cur.execute(
            "UPDATE documents SET status = %s, page_count = %s, total_pii = %s, "
            "mobile_count = %s, email_count = %s, aadhaar_count = %s, pan_count = %s, pin_count = %s, dob_count = %s, "
            "masked_filename = NULL, error_message = NULL, processed_at = CURRENT_TIMESTAMP WHERE id = %s",
            (status, page_count, counts["total"], *[counts["by_category"][c] for c in CATEGORIES], doc_id),
        )


def mark_masked(doc_id, masked_filename):
    with get_cursor(commit=True) as cur:
        cur.execute("UPDATE documents SET status = 'masked', masked_filename = %s, processed_at = CURRENT_TIMESTAMP "
                    "WHERE id = %s", (masked_filename, doc_id))


def mark_failed(doc_id, message):
    with get_cursor(commit=True) as cur:
        cur.execute("UPDATE documents SET status = 'failed', error_message = %s WHERE id = %s",
                    (message[:255], doc_id))


def get_detections(doc_id):
    with get_cursor() as cur:
        cur.execute("SELECT id, category, start_offset, end_offset, masked_value, confidence "
                    "FROM detection_results WHERE document_id = %s ORDER BY start_offset", (doc_id,))
        return cur.fetchall()


# ---------------------------------------------------------------- dashboard
def dashboard_stats():
    """Aggregate statistics, computed with Pandas from the documents table."""
    with get_cursor() as cur:
        cur.execute("SELECT id, original_filename, file_type, status, total_pii, uploaded_at, "
                    + ", ".join(COUNT_COLUMNS.values()) + " FROM documents")
        rows = cur.fetchall()

    df = pd.DataFrame(rows)
    by_category = {c: 0 for c in CATEGORIES}
    if df.empty:
        return {"total_documents": 0, "total_pii": 0, "masked_documents": 0, "documents_with_pii": 0,
                "by_category": by_category, "by_status": {}, "by_file_type": {}, "daily": [], "recent": []}

    for c, col in COUNT_COLUMNS.items():
        by_category[c] = int(pd.to_numeric(df[col]).sum())
    df["uploaded_at"] = pd.to_datetime(df["uploaded_at"])
    daily = (df.groupby(df["uploaded_at"].dt.date)
               .agg(documents=("id", "count"), pii=("total_pii", "sum"))
               .reset_index().sort_values("uploaded_at").tail(14))
    recent = df.sort_values(["uploaded_at", "id"], ascending=False).head(5)
    return {
        "total_documents": int(len(df)),
        "total_pii": int(pd.to_numeric(df["total_pii"]).sum()),
        "masked_documents": int((df["status"] == "masked").sum()),
        "documents_with_pii": int((pd.to_numeric(df["total_pii"]) > 0).sum()),
        "by_category": by_category,
        "by_status": {k: int(v) for k, v in df["status"].value_counts().items()},
        "by_file_type": {k: int(v) for k, v in df["file_type"].value_counts().items()},
        "daily": [{"date": str(r.uploaded_at), "documents": int(r.documents), "pii": int(r.pii)}
                  for r in daily.itertuples()],
        "recent": [{"id": int(r.id), "original_filename": r.original_filename, "status": r.status,
                    "total_pii": int(r.total_pii), "uploaded_at": r.uploaded_at.isoformat()}
                   for r in recent.itertuples()],
    }


# ---------------------------------------------------------------- setup
def init_schema(schema_path=None):
    """Execute schema.sql against the MySQL server (needs CREATE privileges)."""
    if pymysql is None:
        raise DatabaseUnavailable("PyMySQL is not installed.")
    schema_path = schema_path or os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(schema_path, encoding="utf-8") as fh:
        sql = "\n".join(line for line in fh if not line.strip().startswith("--"))
    conn = pymysql.connect(host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
                           password=Config.DB_PASSWORD, charset="utf8mb4")
    try:
        with conn.cursor() as cur:
            for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    if "--init" in sys.argv:
        init_schema()
        print("Schema created in database 'securedoc_ai'.")
    else:
        print("MySQL reachable:", ping())
