"""Feedback loop — lets the user correct classifications.

When the user corrects a classification (e.g. "VS Code is on_task, not
neutral"), the correction is stored in the DB and cached in memory.
Before calling Ollama, the classifier checks the in-memory rules to see
if a matching override exists, skipping inference entirely.

Rules match on (app_name_lower, title_prefix) pairs.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .models import ClassificationResult

if TYPE_CHECKING:
    from .database import Database

logger = logging.getLogger(__name__)


@dataclass
class CorrectionRule:
    """A cached user-correction rule."""
    app_name: str          # lowercased
    title_hint: str        # first 40 chars of window title, lowercased
    category: str
    score: float
    intent_desc: str       # the intent description when correction was made


class FeedbackLoop:
    """In-memory cache of user corrections with DB persistence."""

    def __init__(self, db: "Database") -> None:
        self._db = db
        self._rules: list[CorrectionRule] = []
        self._load_from_db()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def store_correction(
        self,
        app_name: str,
        title_hint: str,
        old_category: str,
        new_category: str,
        old_score: float,
        new_score: float,
        intent_desc: str = "",
    ) -> None:
        """Persist a user correction and update the in-memory cache."""
        self._db.store_user_correction(
            app_name=app_name,
            title_hint=title_hint[:40],
            old_category=old_category,
            new_category=new_category,
            old_score=old_score,
            new_score=new_score,
            intent_desc=intent_desc,
        )
        rule = CorrectionRule(
            app_name=app_name.lower(),
            title_hint=title_hint[:40].lower(),
            category=new_category,
            score=new_score,
            intent_desc=intent_desc.lower(),
        )
        self._rules.append(rule)
        logger.info(
            "Correction stored: %s / %s → %s (%.2f)",
            app_name, title_hint[:40], new_category, new_score,
        )

    def apply_rules(
        self,
        app_name: str,
        window_title: str,
        intent_desc: str,
    ) -> ClassificationResult | None:
        """Check if a cached correction matches. Returns result or None."""
        app_lower = app_name.lower()
        title_prefix = window_title[:40].lower()
        intent_lower = intent_desc.lower()

        for rule in reversed(self._rules):  # most recent first
            if (
                rule.app_name == app_lower
                and rule.title_hint == title_prefix
                and rule.intent_desc == intent_lower
            ):
                logger.debug("Feedback rule matched: %s → %s", app_name, rule.category)
                return ClassificationResult(
                    alignment_score=rule.score,
                    category=rule.category,  # type: ignore[arg-type]
                    reasoning=f"User correction: {rule.category}",
                )
        return None

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _load_from_db(self) -> None:
        """Hydrate the in-memory cache from persisted corrections."""
        rows = self._db.get_user_corrections(limit=500)
        for row in reversed(rows):  # oldest first so newest ends up last
            self._rules.append(
                CorrectionRule(
                    app_name=row["app_name"].lower(),
                    title_hint=row["title_hint"].lower(),
                    category=row["new_category"],
                    score=row.get("new_score", 0.5),
                    intent_desc=row.get("intent_desc", "").lower(),
                )
            )
        logger.info("Loaded %d correction rules from DB", len(self._rules))
