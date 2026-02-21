"""Intervention engine — nudge timing and escalation logic.

All internal duration tracking uses ``time.monotonic()`` for resilience
against system clock changes (NTP, DST, manual adjustments).
``time.time()`` is used *only* for user-facing display and DB logging.
"""

from __future__ import annotations

import logging
import time
from typing import Optional

from .models import ClassificationResult, NudgeLevel

logger = logging.getLogger(__name__)


class InterventionEngine:
    """Decide when and how firmly to nudge the user back on task."""

    def __init__(
        self,
        gentle_threshold_seconds: float = 30,
        firm_threshold_seconds: float = 300,      # 5 min
        strong_threshold_seconds: float = 600,     # 10 min
        min_nudge_interval_seconds: float = 180,   # 3 min
    ) -> None:
        self._gentle_threshold = gentle_threshold_seconds
        self._firm_threshold = firm_threshold_seconds
        self._strong_threshold = strong_threshold_seconds
        self._min_nudge_interval = min_nudge_interval_seconds

        # All monotonic-clock based
        self._misalignment_streak: float = 0.0
        self._last_eval_time: float = time.monotonic()
        self._last_nudge_time: float = 0.0  # 0 means "never nudged"

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def evaluate(self, classification: ClassificationResult) -> NudgeLevel | None:
        """Process a new classification and return a nudge level, or ``None``.

        Returns a :class:`NudgeLevel` only when:
        1. The user has been misaligned long enough to cross a threshold.
        2. Enough time has passed since the last nudge (anti-spam).
        """
        now = time.monotonic()
        elapsed = now - self._last_eval_time
        self._last_eval_time = now

        if classification.alignment_score < 0.3:
            self._misalignment_streak += elapsed
        else:
            self._misalignment_streak = 0.0
            return None

        # Anti-spam: honour minimum interval between nudges
        if self._last_nudge_time > 0:
            since_last_nudge = now - self._last_nudge_time
            if since_last_nudge < self._min_nudge_interval:
                return None

        # Determine escalation level
        level: NudgeLevel | None = None
        if self._misalignment_streak >= self._strong_threshold:
            level = NudgeLevel.STRONG
        elif self._misalignment_streak >= self._firm_threshold:
            level = NudgeLevel.FIRM
        elif self._misalignment_streak >= self._gentle_threshold:
            level = NudgeLevel.GENTLE

        if level is not None:
            self._last_nudge_time = now
            logger.info(
                "Nudge triggered: level=%s streak=%.0fs",
                level.value,
                self._misalignment_streak,
            )

        return level

    def reset(self) -> None:
        """Reset all tracking state (e.g. when intent changes)."""
        self._misalignment_streak = 0.0
        self._last_eval_time = time.monotonic()
        self._last_nudge_time = 0.0
