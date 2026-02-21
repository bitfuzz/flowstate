"""The Stream — horizontal Gantt-chart activity timeline.

Renders a scrollable timeline of activity blocks coloured by category
(on_task, related, neutral, distracting).  Each block's width is
proportional to its duration.  A live "now" cursor pulses at the
right edge during an active session.

Data is pulled from the database at set intervals and whenever new
activities arrive via signals.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from PySide6.QtCore import QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from .styles.aurora import (
    BASE_BG,
    CATEGORY_COLORS,
    CYAN,
    SURFACE,
    TEXT_DIM,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    FONT_FAMILY,
)
from .components.glass_card import GlassCard


@dataclass
class _Block:
    """One activity segment on the timeline."""
    start: float   # epoch seconds
    end: float
    category: str
    app_name: str
    score: float


class TimelineBar(QWidget):
    """Custom-painted horizontal bar showing activity blocks."""

    TRACK_HEIGHT = 32
    MIN_BLOCK_WIDTH = 3

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(self.TRACK_HEIGHT + 36)  # bar + labels
        self._blocks: list[_Block] = []
        self._window_seconds: float = 3600.0  # 1-hour window default
        self._session_start: float = 0.0
        self._live = False

        self._pulse_timer = QTimer(self)
        self._pulse_timer.timeout.connect(self.update)
        self._pulse_timer.start(1000)  # redraw every second for live cursor

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------

    def set_blocks(self, blocks: list[_Block]) -> None:
        self._blocks = blocks
        self.update()

    def set_session_start(self, ts: float) -> None:
        self._session_start = ts

    def set_live(self, live: bool) -> None:
        self._live = live

    def set_window(self, seconds: float) -> None:
        self._window_seconds = max(300.0, seconds)

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------

    def paintEvent(self, event: object) -> None:  # noqa: N802
        if not self._blocks and not self._live:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.TRACK_HEIGHT)
        y_offset = 20.0  # leave room for time labels

        # Determine time bounds
        now = time.time()
        if self._session_start > 0:
            t_start = self._session_start
        elif self._blocks:
            t_start = self._blocks[0].start
        else:
            t_start = now - self._window_seconds

        t_end = now if self._live else (
            max(b.end for b in self._blocks) if self._blocks else now
        )
        span = max(t_end - t_start, 60.0)

        # Background track
        track_rect = QRectF(0, y_offset, w, h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(SURFACE))
        p.drawRoundedRect(track_rect, 6, 6)

        # Draw blocks
        for block in self._blocks:
            x1 = ((block.start - t_start) / span) * w
            x2 = ((block.end - t_start) / span) * w
            bw = max(x2 - x1, self.MIN_BLOCK_WIDTH)
            color = QColor(CATEGORY_COLORS.get(block.category, "#6B7280"))
            color.setAlphaF(0.7 + block.score * 0.3)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(x1, y_offset + 2, bw, h - 4), 4, 4)

        # Live cursor (pulsing cyan line)
        if self._live:
            cx = w - 2
            pen = QPen(QColor(CYAN))
            pen.setWidthF(2.0)
            p.setPen(pen)
            p.drawLine(int(cx), int(y_offset), int(cx), int(y_offset + h))

        # Time labels
        label_font = QFont(FONT_FAMILY, 9)
        p.setFont(label_font)
        p.setPen(QColor(TEXT_DIM))

        # Start time
        start_str = time.strftime("%H:%M", time.localtime(t_start))
        p.drawText(QRectF(0, 0, 50, 16), Qt.AlignmentFlag.AlignLeft, start_str)

        # End / now
        end_str = time.strftime("%H:%M", time.localtime(t_end))
        p.drawText(QRectF(w - 50, 0, 50, 16), Qt.AlignmentFlag.AlignRight, end_str)

        # Duration label
        dur_min = span / 60
        dur_str = f"{dur_min:.0f}m"
        p.drawText(
            QRectF(0, y_offset + h + 2, w, 16),
            Qt.AlignmentFlag.AlignCenter,
            dur_str,
        )

        p.end()


class StreamGantt(QWidget):
    """The Stream panel — timeline view of activity."""

    def __init__(self, db: object, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._db = db

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # Header
        header = QLabel("The Stream")
        header.setObjectName("headerLabel")
        layout.addWidget(header)

        subtitle = QLabel("Your activity timeline for the current session")
        subtitle.setObjectName("subLabel")
        layout.addWidget(subtitle)

        # Timeline card
        card = GlassCard(self)
        self._timeline = TimelineBar()
        card.add_widget(self._timeline)
        layout.addWidget(card)

        # Legend
        legend_row = QHBoxLayout()
        legend_row.setSpacing(16)
        for cat, color in CATEGORY_COLORS.items():
            swatch = QLabel(f"● {cat.replace('_', ' ')}")
            swatch.setStyleSheet(f"color: {color}; font-size: 11px;")
            legend_row.addWidget(swatch)
        legend_row.addStretch()
        layout.addLayout(legend_row)

        # Stats summary
        self._stats_card = GlassCard(self)
        self._stats_label = QLabel("No session data yet")
        self._stats_label.setObjectName("subLabel")
        self._stats_label.setWordWrap(True)
        self._stats_card.add_widget(self._stats_label)
        layout.addWidget(self._stats_card)

        layout.addStretch()

        # Refresh timer
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self.refresh)
        self._refresh_timer.start(5000)

    # ------------------------------------------------------------------
    # Data loading
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        """Reload timeline data from the database."""
        from focusflow.backend.intent_engine import IntentEngine
        from focusflow.backend.database import Database

        db: Database = self._db  # type: ignore[assignment]
        intent = db.get_active_intent()
        if intent is None:
            self._timeline.set_blocks([])
            self._timeline.set_live(False)
            self._stats_label.setText("No active session")
            return

        session_id = db.get_active_session_id(intent.id)  # type: ignore[arg-type]
        if session_id is None:
            return

        rows = db.get_session_activities(session_id)
        if not rows:
            return

        # Build blocks — merge consecutive same-category activities
        blocks: list[_Block] = []
        for i, row in enumerate(rows):
            ts = row["timestamp"]
            cat = row.get("category", "neutral") or "neutral"
            score = row.get("alignment_score") or 0.5
            app = row.get("app_name", "")

            # Estimate end time as next activity's start or now
            if i + 1 < len(rows):
                end = rows[i + 1]["timestamp"]
            else:
                end = time.time()

            if blocks and blocks[-1].category == cat and blocks[-1].app_name == app:
                blocks[-1].end = end
            else:
                blocks.append(_Block(start=ts, end=end, category=cat, app_name=app, score=score))

        self._timeline.set_blocks(blocks)
        self._timeline.set_session_start(rows[0]["timestamp"])
        self._timeline.set_live(True)

        # Stats summary
        summary = db.get_session_alignment_summary(session_id)
        total = summary.get("total", 0)
        avg = summary.get("avg_score") or 0
        on_task = summary.get("on_task", 0)
        distracting = summary.get("distracting", 0)
        self._stats_label.setText(
            f"Activities: {total}  |  Avg alignment: {avg:.0%}  |  "
            f"On-task: {on_task}  |  Distracting: {distracting}"
        )

    def on_new_activity(self, event: object, classification: object, intent: object) -> None:
        """Slot for activity_classified signal — triggers refresh."""
        self.refresh()
