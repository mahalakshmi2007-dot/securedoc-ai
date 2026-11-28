"""
OFFLINE DEMO RUNNER - for environments WITHOUT a MySQL server.

Starts SecureDoc AI with the TEST-ONLY SQLite stand-in injected, so the UI
can be explored or screenshotted. This is NOT how the application is meant
to run; use `python app.py` with MySQL configured in .env for real use.

Usage:  python tests/run_demo_without_mysql.py [port] [data_dir]
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import database  # noqa: E402
import sqlite_standin  # noqa: E402
from config import Config  # noqa: E402

port = int(sys.argv[1]) if len(sys.argv) > 1 else 5050
data_dir = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp(prefix="securedoc_demo_")
os.makedirs(data_dir, exist_ok=True)
Config.UPLOAD_FOLDER = os.path.join(data_dir, "uploads")
Config.PROCESSED_FOLDER = os.path.join(data_dir, "processed")
database.connection_factory = sqlite_standin.make_factory(os.path.join(data_dir, "demo.db"))
database.BACKEND_LABEL = "Test stand-in (not MySQL)"

print("=" * 70)
print(" DEMO MODE: using the TEST-ONLY SQLite stand-in, NOT MySQL.")
print(f" Data dir: {data_dir}")
print("=" * 70)

import app as app_module  # noqa: E402

app_module.create_app().run(host="127.0.0.1", port=port, debug=False)
