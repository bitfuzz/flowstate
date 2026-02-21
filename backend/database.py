"""SQLite database layer for FocusFlow.

Thread-safe via a global lock around all writes.  WAL mode enabled for
concurrent read performance.  All tables are created on first init.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

from .models import (
    ClassificationResult,
    Intent,
    IntentStatus,
    IntentType,
    NudgeLevel,
    WindowEvent,
)

_DB_NAME = "focusflow.db"


class Database:
    """Lightweight wrapper around a single SQLite connection."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._path = str(db_path or _DB_NAME)
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._init_db()

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------

    def _init_db(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA busy_timeout=5000;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS intents (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    description     TEXT    NOT NULL,
                    intent_type     TEXT    NOT NULL DEFAULT 'deep_work',
                    keywords        TEXT    NOT NULL DEFAULT '[]',
                    duration_minutes INTEGER NOT NULL DEFAULT 25,
                    created_at      REAL    NOT NULL,
                    status          TEXT    NOT NULL DEFAULT 'active'
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    intent_id   INTEGER NOT NULL REFERENCES intents(id),
                    start_time  REAL    NOT NULL,
                    end_time    REAL,
                    status      TEXT    NOT NULL DEFAULT 'active'
                );

                CREATE TABLE IF NOT EXISTS activities (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id      INTEGER REFERENCES sessions(id),
                    timestamp       REAL    NOT NULL,
                    app_name        TEXT    NOT NULL DEFAULT '',
                    window_title    TEXT    NOT NULL DEFAULT '',
                    url             TEXT    DEFAULT '',
                    alignment_score REAL,
                    category        TEXT    DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS interventions (
                    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id              INTEGER REFERENCES sessions(id),
                    timestamp               REAL    NOT NULL,
                    level                   TEXT    NOT NULL,
                    acknowledged            INTEGER NOT NULL DEFAULT 0,
                    dismissed_after_seconds REAL
                );

                CREATE TABLE IF NOT EXISTS app_knowledge (
                    app_name              TEXT PRIMARY KEY,
                    category              TEXT,
                    description           TEXT,
                    typical_productivity  REAL,
                    source                TEXT DEFAULT 'inferred',
                    last_updated          REAL
                );

                CREATE TABLE IF NOT EXISTS user_corrections (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp   REAL    NOT NULL,
                    app_name    TEXT    NOT NULL DEFAULT '',
                    title_hint  TEXT    NOT NULL DEFAULT '',
                    old_category TEXT   NOT NULL DEFAULT '',
                    new_category TEXT   NOT NULL DEFAULT '',
                    old_score   REAL,
                    new_score   REAL,
                    intent_desc TEXT    NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_activities_timestamp
                    ON activities(timestamp);
                """
            )
            self._conn.commit()

    # ------------------------------------------------------------------
    # Intent CRUD
    # ------------------------------------------------------------------

    def create_intent(
        self,
        description: str,
        intent_type: IntentType = IntentType.DEEP_WORK,
        keywords: list[str] | None = None,
        duration_minutes: int = 25,
    ) -> int:
        now = time.time()
        kw_json = json.dumps(keywords or [])
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO intents
                   (description, intent_type, keywords, duration_minutes, created_at, status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (description, intent_type.value, kw_json, duration_minutes, now, IntentStatus.ACTIVE.value),
            )
            self._conn.commit()
            return cur.lastrowid  # type: ignore[return-value]

    def get_active_intent(self) -> Intent | None:
        row = self._conn.execute(
            "SELECT * FROM intents WHERE status = ? ORDER BY created_at DESC LIMIT 1",
            (IntentStatus.ACTIVE.value,),
        ).fetchone()
        if row is None:
            return None
        return self._row_to_intent(row)

    def update_intent_status(self, intent_id: int, status: IntentStatus) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE intents SET status = ? WHERE id = ?",
                (status.value, intent_id),
            )
            self._conn.commit()

    def update_intent_duration(self, intent_id: int, duration_minutes: int) -> None:
        """Update the duration for an intent (e.g. when extending a session)."""
        with self._lock:
            self._conn.execute(
                "UPDATE intents SET duration_minutes = ? WHERE id = ?",
                (duration_minutes, intent_id),
            )
            self._conn.commit()

    def list_recent_intents(self, limit: int = 10) -> list[Intent]:
        """Return the most recent intents (any status), newest first."""
        rows = self._conn.execute(
            "SELECT * FROM intents ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [self._row_to_intent(r) for r in rows]

    def get_intent_by_id(self, intent_id: int) -> Intent | None:
        row = self._conn.execute(
            "SELECT * FROM intents WHERE id = ?",
            (intent_id,),
        ).fetchone()
        return self._row_to_intent(row) if row else None

    def delete_intent(self, intent_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM activities WHERE session_id IN (SELECT id FROM sessions WHERE intent_id = ?)", (intent_id,))
            self._conn.execute("DELETE FROM interventions WHERE session_id IN (SELECT id FROM sessions WHERE intent_id = ?)", (intent_id,))
            self._conn.execute("DELETE FROM sessions WHERE intent_id = ?", (intent_id,))
            self._conn.execute("DELETE FROM intents WHERE id = ?", (intent_id,))
            self._conn.commit()

    # ------------------------------------------------------------------
    # Session helpers
    # ------------------------------------------------------------------

    def create_session(self, intent_id: int) -> int:
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO sessions (intent_id, start_time, status) VALUES (?, ?, ?)",
                (intent_id, now, "active"),
            )
            self._conn.commit()
            return cur.lastrowid  # type: ignore[return-value]

    def end_session(self, session_id: int) -> None:
        now = time.time()
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET end_time = ?, status = 'completed' WHERE id = ?",
                (now, session_id),
            )
            self._conn.commit()

    def get_active_session_id(self, intent_id: int) -> int | None:
        row = self._conn.execute(
            "SELECT id FROM sessions WHERE intent_id = ? AND status = 'active' ORDER BY start_time DESC LIMIT 1",
            (intent_id,),
        ).fetchone()
        return row["id"] if row else None

    # ------------------------------------------------------------------
    # Activity logging
    # ------------------------------------------------------------------

    def log_activity(
        self,
        session_id: int | None,
        event: WindowEvent,
        classification: ClassificationResult | None = None,
        url: str = "",
    ) -> None:
        with self._lock:
            self._conn.execute(
                """INSERT INTO activities
                   (session_id, timestamp, app_name, window_title, url, alignment_score, category)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    session_id,
                    event.timestamp,
                    event.app_name,
                    event.window_title,
                    url,
                    classification.alignment_score if classification else None,
                    classification.category if classification else "",
                ),
            )
            self._conn.commit()

    # ------------------------------------------------------------------
    # Intervention logging
    # ------------------------------------------------------------------

    def log_intervention(
        self,
        session_id: int | None,
        level: NudgeLevel,
        acknowledged: bool = False,
        dismissed_after_seconds: float | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """INSERT INTO interventions
                   (session_id, timestamp, level, acknowledged, dismissed_after_seconds)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    session_id,
                    time.time(),
                    level.value,
                    int(acknowledged),
                    dismissed_after_seconds,
                ),
            )
            self._conn.commit()

    # ------------------------------------------------------------------
    # Activity updates
    # ------------------------------------------------------------------

    def update_activity_category(
        self, activity_id: int, new_category: str, new_score: float
    ) -> None:
        """Update the category and score for a single activity row."""
        with self._lock:
            self._conn.execute(
                "UPDATE activities SET category = ?, alignment_score = ? WHERE id = ?",
                (new_category, new_score, activity_id),
            )
            self._conn.commit()

    def update_activities_retroactively(
        self, app_name: str, window_title: str, new_category: str, new_score: float
    ) -> None:
        """Update category and score everywhere for this specific app and title."""
        with self._lock:
            self._conn.execute(
                "UPDATE activities SET category = ?, alignment_score = ? WHERE app_name = ? AND window_title = ?",
                (new_category, new_score, app_name, window_title),
            )
            self._conn.commit()

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get_session_activities(self, session_id: int) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM activities WHERE session_id = ? ORDER BY timestamp",
            (session_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_activities_in_range(
        self, start_ts: float, end_ts: float,
    ) -> list[dict]:
        """Return all activities between two timestamps (inclusive)."""
        rows = self._conn.execute(
            "SELECT * FROM activities WHERE timestamp >= ? AND timestamp <= ? "
            "ORDER BY timestamp",
            (start_ts, end_ts),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_sessions_in_range(
        self, start_ts: float, end_ts: float,
    ) -> list[dict]:
        """Return sessions overlapping with the given time window."""
        rows = self._conn.execute(
            "SELECT s.*, i.description, i.intent_type "
            "FROM sessions s JOIN intents i ON s.intent_id = i.id "
            "WHERE s.start_time <= ? AND (s.end_time >= ? OR s.end_time IS NULL) "
            "ORDER BY s.start_time",
            (end_ts, start_ts),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_session_alignment_summary(self, session_id: int) -> dict:
        """Return aggregate alignment stats for a session."""
        row = self._conn.execute(
            "SELECT COUNT(*) as total, "
            "AVG(alignment_score) as avg_score, "
            "SUM(CASE WHEN category='on_task' THEN 1 ELSE 0 END) as on_task, "
            "SUM(CASE WHEN category='related' THEN 1 ELSE 0 END) as related, "
            "SUM(CASE WHEN category='neutral' THEN 1 ELSE 0 END) as neutral, "
            "SUM(CASE WHEN category='distracting' THEN 1 ELSE 0 END) as distracting "
            "FROM activities WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return dict(row) if row else {}

    def get_session_interventions(self, session_id: int) -> list[dict]:
        """Return all interventions for a session."""
        rows = self._conn.execute(
            "SELECT * FROM interventions WHERE session_id = ? ORDER BY timestamp",
            (session_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_daily_summary(self, day_start_ts: float, day_end_ts: float) -> dict:
        """Return aggregate stats for a day."""
        row = self._conn.execute(
            "SELECT COUNT(*) as total_activities, "
            "AVG(alignment_score) as avg_score, "
            "SUM(CASE WHEN category='on_task' THEN 1 ELSE 0 END) as on_task, "
            "SUM(CASE WHEN category='related' THEN 1 ELSE 0 END) as related, "
            "SUM(CASE WHEN category='neutral' THEN 1 ELSE 0 END) as neutral, "
            "SUM(CASE WHEN category='distracting' THEN 1 ELSE 0 END) as distracting "
            "FROM activities WHERE timestamp >= ? AND timestamp <= ?",
            (day_start_ts, day_end_ts),
        ).fetchone()
        return dict(row) if row else {}

    def get_top_apps_in_range(self, start_ts: float, end_ts: float, limit: int = 5) -> list[dict]:
        """Return the most frequent applications in a time range based on activity counts."""
        rows = self._conn.execute(
            "SELECT app_name, category, COUNT(*) as count "
            "FROM activities "
            "WHERE timestamp >= ? AND timestamp <= ? AND app_name != '' "
            "GROUP BY app_name "
            "ORDER BY count DESC LIMIT ?",
            (start_ts, end_ts, limit),
        ).fetchall()
        return [dict(r) for r in rows]


    # ------------------------------------------------------------------
    # User corrections (feedback loop)
    # ------------------------------------------------------------------

    def store_user_correction(
        self,
        app_name: str,
        title_hint: str,
        old_category: str,
        new_category: str,
        old_score: float,
        new_score: float,
        intent_desc: str = "",
    ) -> int:
        """Persist a user correction for the feedback loop."""
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO user_corrections "
                "(timestamp, app_name, title_hint, old_category, new_category, "
                " old_score, new_score, intent_desc) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (time.time(), app_name, title_hint, old_category, new_category,
                 old_score, new_score, intent_desc),
            )
            self._conn.commit()
            return cur.lastrowid  # type: ignore[return-value]

    def get_user_corrections(self, limit: int = 200) -> list[dict]:
        """Return the most recent user corrections."""
        rows = self._conn.execute(
            "SELECT * FROM user_corrections ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_intent(row: sqlite3.Row) -> Intent:
        return Intent(
            id=row["id"],
            description=row["description"],
            intent_type=IntentType(row["intent_type"]),
            keywords=json.loads(row["keywords"]),
            duration_minutes=row["duration_minutes"],
            created_at=row["created_at"],
            status=IntentStatus(row["status"]),
        )
