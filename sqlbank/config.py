"""Paths and runtime limits.  Everything is overridable by environment variable."""
from __future__ import annotations

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP_ROOT = HERE.parent

#: The Phase 2.6 corpus.  Opened READ-ONLY.  Never written to by this application.
DATASET_ROOT = Path(os.environ.get(
    "SQLBANK_DATASET_ROOT", str(APP_ROOT.parent / "sql_extraction" / "data"))).resolve()
QUESTIONS_DIR = DATASET_ROOT / "questions"
DATASETS_DIR = DATASET_ROOT / "datasets"

#: Writable application state (progress DB, logs).  Never inside DATASET_ROOT.
VAR_DIR = Path(os.environ.get("SQLBANK_VAR_DIR", str(APP_ROOT / "var"))).resolve()
PROGRESS_DB = VAR_DIR / "progress.db"

WEB_DIR = APP_ROOT / "web"

# ---- execution limits ---------------------------------------------------- #
QUERY_TIMEOUT_MS = int(os.environ.get("SQLBANK_QUERY_TIMEOUT_MS", "5000"))
SETUP_TIMEOUT_MS = int(os.environ.get("SQLBANK_SETUP_TIMEOUT_MS", "10000"))
MAX_ROWS_RETURNED = int(os.environ.get("SQLBANK_MAX_ROWS", "2000"))
MAX_ROWS_SCANNED = int(os.environ.get("SQLBANK_MAX_ROWS_SCANNED", "200000"))
MAX_CELL_CHARS = int(os.environ.get("SQLBANK_MAX_CELL_CHARS", "4096"))
MAX_SQL_CHARS = int(os.environ.get("SQLBANK_MAX_SQL_CHARS", "20000"))

#: Which adapter serves a dialect that has no server in this environment.
#: SQLite is a DEVELOPMENT FALLBACK only; a SQLite verdict is never PostgreSQL validation.
DEV_FALLBACK_ENGINE = os.environ.get("SQLBANK_DEV_FALLBACK_ENGINE", "sqlite")
ALLOW_DEV_FALLBACK = os.environ.get("SQLBANK_ALLOW_DEV_FALLBACK", "1") not in ("0", "false", "")

DEFAULT_DIALECT = os.environ.get("SQLBANK_DEFAULT_DIALECT", "postgresql")
POSTGRES_DSN = os.environ.get("SQLBANK_POSTGRES_DSN", "")
MYSQL_DSN = os.environ.get("SQLBANK_MYSQL_DSN", "")
# MySQL does not make DDL transactional, so the native adapter creates an
# isolated database per execution and removes it afterwards.  The account in
# SQLBANK_MYSQL_DSN therefore needs CREATE/DROP DATABASE only for databases
# matching this prefix (grant that as narrowly as your MySQL deployment allows).
MYSQL_SCRATCH_PREFIX = os.environ.get("SQLBANK_MYSQL_SCRATCH_PREFIX", "sqlbank_scratch_")

HOST = os.environ.get("SQLBANK_HOST", "127.0.0.1")
PORT = int(os.environ.get("SQLBANK_PORT", "8770"))


def ensure_var_dir() -> None:
    VAR_DIR.mkdir(parents=True, exist_ok=True)
