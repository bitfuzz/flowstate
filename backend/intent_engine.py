"""Intent engine — manages focus session lifecycle.

Enforces a single active intent at a time.  Creating a new session
automatically pauses any currently active intent.
"""

from __future__ import annotations

import re
from typing import Optional

from .database import Database
from .models import Intent, IntentStatus, IntentType


class IntentEngine:
    """High-level intent & session management backed by the DB layer."""

    def __init__(self, db: Database) -> None:
        self._db = db

    # ------------------------------------------------------------------
    # Session lifecycle
    # ------------------------------------------------------------------

    def start_session(
        self,
        description: str,
        intent_type: IntentType = IntentType.DEEP_WORK,
        duration_minutes: int = 25,
        keywords: list[str] | None = None,
    ) -> Intent:
        """Create a new intent + session.  Pauses any active intent first."""
        # Pause existing active intent
        active = self.get_active()
        if active and active.id is not None:
            self.pause(active.id)

        # Auto-extract keywords from description if none provided
        if not keywords:
            keywords = self._extract_keywords(description)

        intent_id = self._db.create_intent(
            description=description,
            intent_type=intent_type,
            keywords=keywords,
            duration_minutes=duration_minutes,
        )
        self._db.create_session(intent_id)

        return Intent(
            id=intent_id,
            description=description,
            intent_type=intent_type,
            keywords=keywords,
            duration_minutes=duration_minutes,
            status=IntentStatus.ACTIVE,
        )

    def get_active(self) -> Intent | None:
        """Return the currently active intent, or ``None``."""
        return self._db.get_active_intent()

    def pause(self, intent_id: int) -> None:
        self._db.update_intent_status(intent_id, IntentStatus.PAUSED)

    def resume(self, intent_id: int) -> None:
        # Pause anything else first
        active = self.get_active()
        if active and active.id is not None and active.id != intent_id:
            self.pause(active.id)
        self._db.update_intent_status(intent_id, IntentStatus.ACTIVE)
        # Ensure there's a session row
        if self._db.get_active_session_id(intent_id) is None:
            self._db.create_session(intent_id)

    def complete(self, intent_id: int) -> None:
        session_id = self._db.get_active_session_id(intent_id)
        if session_id is not None:
            self._db.end_session(session_id)
        self._db.update_intent_status(intent_id, IntentStatus.COMPLETED)

    def delete(self, intent_id: int) -> bool:
        """Delete an intent and all associated data. Returns True if found."""
        intent = self._db.get_intent_by_id(intent_id)
        if intent is None:
            return False
        # If it's active, clear it first
        if intent.status == IntentStatus.ACTIVE:
            self.complete(intent_id)
        self._db.delete_intent(intent_id)
        return True

    def list_recent(self, limit: int = 10) -> list[Intent]:
        return self._db.list_recent_intents(limit)

    def get_by_id(self, intent_id: int) -> Intent | None:
        return self._db.get_intent_by_id(intent_id)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    _STOP_WORDS = frozenset(
        "a an the and or but for to in on at of is it i my me do no "
        "this that with from by be am are was were will would can could "
        "should shall may might must have has had let get got".split()
    )

    def _extract_keywords(self, description: str) -> list[str]:
        """Naive keyword extraction: lowercase, strip noise, deduplicate."""
        tokens = re.findall(r"[a-zA-Z0-9#+]+", description.lower())
        seen: set[str] = set()
        keywords: list[str] = []
        for t in tokens:
            if t not in self._STOP_WORDS and t not in seen and len(t) > 1:
                seen.add(t)
                keywords.append(t)
        return keywords
