"""Local persistent practice progress, deliberately separate from the corpus."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from datetime import datetime, timezone

from . import config


class ProgressStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or config.PROGRESS_DB)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _conn(self):
        return sqlite3.connect(self.path)

    def _init(self):
        with self._conn() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS question_progress (
                question_id TEXT PRIMARY KEY,
                attempted INTEGER NOT NULL DEFAULT 0,
                solved INTEGER NOT NULL DEFAULT 0,
                bookmarked INTEGER NOT NULL DEFAULT 0,
                manually_completed INTEGER NOT NULL DEFAULT 0,
                attempts INTEGER NOT NULL DEFAULT 0,
                accepted_count INTEGER NOT NULL DEFAULT 0,
                last_verdict TEXT,
                updated_at TEXT
            );
            """)
            columns = {row[1] for row in c.execute("PRAGMA table_info(question_progress)").fetchall()}
            if "accepted_count" not in columns:
                c.execute("ALTER TABLE question_progress ADD COLUMN accepted_count INTEGER NOT NULL DEFAULT 0")
            if "manually_completed" not in columns:
                c.execute("ALTER TABLE question_progress ADD COLUMN manually_completed INTEGER NOT NULL DEFAULT 0")

    def _ensure(self, qid):
        with self._conn() as c:
            c.execute(
                "INSERT OR IGNORE INTO question_progress(question_id) VALUES (?)",
                (qid,),
            )

    def record_attempt(self, qid: str, verdict: str | None = None):
        now = datetime.now(timezone.utc).isoformat()
        self._ensure(qid)
        with self._conn() as c:
            c.execute(
                """UPDATE question_progress
                   SET attempted=1, attempts=attempts+1,
                       solved=CASE WHEN ?='Accepted' THEN 1 ELSE solved END,
                       accepted_count=accepted_count + CASE WHEN ?='Accepted' THEN 1 ELSE 0 END,
                       last_verdict=?, updated_at=?
                   WHERE question_id=?""",
                (verdict, verdict, verdict, now, qid),
            )

    def set_bookmarked(self, qid: str, bookmarked: bool):
        now = datetime.now(timezone.utc).isoformat()
        self._ensure(qid)
        with self._conn() as c:
            c.execute(
                "UPDATE question_progress SET bookmarked=?, updated_at=? WHERE question_id=?",
                (1 if bookmarked else 0, now, qid),
            )

    def set_completed(self, qid: str, completed: bool):
        """Record a learner's manual completion without changing judge results."""
        now = datetime.now(timezone.utc).isoformat()
        self._ensure(qid)
        with self._conn() as c:
            c.execute(
                "UPDATE question_progress SET manually_completed=?, updated_at=? WHERE question_id=?",
                (1 if completed else 0, now, qid),
            )

    def get(self, qid: str) -> dict:
        self._ensure(qid)
        with self._conn() as c:
            row = c.execute(
                """SELECT question_id, attempted, solved, bookmarked, manually_completed, attempts, accepted_count, last_verdict, updated_at
                   FROM question_progress WHERE question_id=?""", (qid,)
            ).fetchone()
        return {
            "question_id": row[0], "attempted": bool(row[1]), "solved": bool(row[2] or row[4]),
            "bookmarked": bool(row[3]), "manually_completed": bool(row[4]), "attempts": row[5],
            "accepted_count": row[6], "last_verdict": row[7], "updated_at": row[8],
        }

    def all(self) -> dict[str, dict]:
        with self._conn() as c:
            rows = c.execute(
                """SELECT question_id, attempted, solved, bookmarked, manually_completed, attempts, accepted_count, last_verdict, updated_at
                   FROM question_progress"""
            ).fetchall()
        return {
            row[0]: {
                "question_id": row[0], "attempted": bool(row[1]), "solved": bool(row[2] or row[4]),
                "bookmarked": bool(row[3]), "manually_completed": bool(row[4]), "attempts": row[5],
                "accepted_count": row[6], "last_verdict": row[7], "updated_at": row[8],
            }
            for row in rows
        }

    def summary(self) -> dict:
        with self._conn() as c:
            attempted, solved, bookmarked, manually_completed, attempts, accepted = c.execute(
                """SELECT COALESCE(SUM(attempted),0),
                          COALESCE(SUM(CASE WHEN solved=1 OR manually_completed=1 THEN 1 ELSE 0 END),0),
                          COALESCE(SUM(bookmarked),0), COALESCE(SUM(manually_completed),0),
                          COALESCE(SUM(attempts),0), COALESCE(SUM(accepted_count),0)
                   FROM question_progress"""
            ).fetchone()
        return {"attempted": attempted, "solved": solved, "bookmarked": bookmarked,
                "manually_completed": manually_completed, "submissions": attempts, "accepted": accepted}
