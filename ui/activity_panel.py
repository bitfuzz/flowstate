"""Activity panel — timeline chart + activity log with correction support.

Shows a segmented timeline bar and a scrollable list of classified
activities.  Each row has a category pill that can be clicked to cycle
through categories (on_task → related → neutral → distracting → on_task …)
which stores a user correction and updates the activity in the database.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QComboBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .styles.aurora import (
    CATEGORY_COLORS,
    SURFACE,
    TEXT_DIM,
    TEXT_SECONDARY,
)
from .components.glass_card import GlassCard

if TYPE_CHECKING:
    from focusflow.backend.main import FocusFlowApp


# Category cycle order
_CATEGORIES = ["on_task", "related", "neutral", "distracting"]


# ---------------------------------------------------------------------------
# Segmented timeline bar (larger version for the activity tab)
# ---------------------------------------------------------------------------


class _TimelineBar(QWidget):
    """Horizontal bar showing coloured activity segments with hover."""

    BAR_HEIGHT = 28

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(self.BAR_HEIGHT + 8)
        self.setMouseTracking(True)
        self._segments: list[dict] = []
        self._session_start: float = 0.0
        self._live = False
        self._hit_rects: list[tuple[QRectF, str, str]] = []  # (rect, app, cat)

    def set_segments(self, segs: list[dict]) -> None:
        self._segments = segs
        self.update()

    def set_session_start(self, ts: float) -> None:
        self._session_start = ts

    def set_live(self, live: bool) -> None:
        self._live = live
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802
        if not self._segments and not self._live:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.BAR_HEIGHT)
        y0 = h / 2.0 - 2.0  # Center a 4px line vertically

        now = time.time()
        t_start = self._session_start if self._session_start > 0 else (
            self._segments[0]["start"] if self._segments else now - 60
        )
        t_end = now if self._live else (
            max(s["end"] for s in self._segments) if self._segments else now
        )
        span = max(t_end - t_start, 30.0)

        # Flat Base Track
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(SURFACE))
        p.drawRect(QRectF(0, y0, w, 4))

        # Minimalist Continuous Segments (No Gaps, No Radius)
        self._hit_rects.clear()
        for seg in self._segments:
            x1 = ((seg["start"] - t_start) / span) * w
            x2 = ((seg["end"] - t_start) / span) * w
            bw = max(x2 - x1, 1)  # No gap
            rect = QRectF(x1, y0, bw, 4)
            color = QColor(CATEGORY_COLORS.get(seg["category"], "#6B7280"))
            p.setBrush(color)
            p.drawRect(rect)  # Sharp rectangles
            app = seg.get("app", "").replace(".exe", "")
            
            # Hit area covers the full height of the bar for hover reliability
            hit_rect = QRectF(x1, 0, bw, h)
            self._hit_rects.append((hit_rect, app, seg["category"]))

        # Live cursor (thin slice)
        if self._live and self._segments:
            cx = w - 2
            p.setBrush(QColor("#EF4444"))
            p.drawRect(QRectF(cx, y0 - 2, 2, 8))

        p.end()

    def mouseMoveEvent(self, event: object) -> None:  # noqa: N802
        pos = event.position() if hasattr(event, "position") else QPointF(event.x(), event.y())  # type: ignore[union-attr]
        for rect, app, cat in self._hit_rects:
            if rect.contains(pos):
                self.setToolTip(f"{app}  •  {cat}")
                return
        self.setToolTip("")


# ---------------------------------------------------------------------------
# Single activity row
# ---------------------------------------------------------------------------


class _ActivityRow(QWidget):
    """One row: timestamp | app name + title | category pill (clickable)."""

    # Signal emitted when a user corrects an activity
    correction_made = Signal()

    def __init__(
        self,
        activity: dict,
        backend: "FocusFlowApp",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._activity = activity
        self._backend = backend
        self.setFixedHeight(44)
        
        self._is_updating = False

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(12)

        # Timestamp
        ts = time.localtime(activity["timestamp"])
        time_str = time.strftime("%H:%M:%S", ts)
        time_lbl = QLabel(time_str)
        time_lbl.setFixedWidth(72)
        time_lbl.setStyleSheet(
            f"font-size: 12px; font-family: 'JetBrains Mono', monospace; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        row.addWidget(time_lbl)

        # App + title
        app = activity.get("app_name", "").replace(".exe", "")
        title = activity.get("window_title", "")
        # Truncate title
        if len(title) > 60:
            title = title[:57] + "…"
        desc_lbl = QLabel(f"{app}  —  {title}")
        desc_lbl.setStyleSheet(
            f"font-size: 13px; color: {TEXT_SECONDARY}; background: transparent;"
        )
        row.addWidget(desc_lbl, 1)

        # Score
        score = activity.get("alignment_score")
        score_str = f"{score:.0%}" if score is not None else "—"
        score_lbl = QLabel(score_str)
        score_lbl.setFixedWidth(48)
        score_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        score_lbl.setStyleSheet(
            f"font-size: 12px; color: {TEXT_DIM}; background: transparent;"
        )
        row.addWidget(score_lbl)

        # Category Dropdown
        cat = activity.get("category", "neutral") or "neutral"
        self._cat_combo = QComboBox()
        self._cat_combo.setFixedSize(120, 28)
        self._cat_combo.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        
        # Add categories
        for c in _CATEGORIES:
            self._cat_combo.addItem(c.replace("_", " ").upper(), userData=c)
        
        self._is_updating = True
        idx = self._cat_combo.findData(cat)
        if idx >= 0:
            self._cat_combo.setCurrentIndex(idx)
        self._is_updating = False

        self._cat_combo.currentIndexChanged.connect(self._on_combo_changed)
        row.addWidget(self._cat_combo)

    def _on_combo_changed(self, idx: int) -> None:
        if self._is_updating:
            return
            
        old_cat = self._activity.get("category", "neutral") or "neutral"
        new_cat = self._cat_combo.itemData(idx)
        if old_cat == new_cat:
            return

        # Score follows category
        _CAT_SCORES = {"on_task": 0.9, "related": 0.7, "neutral": 0.5, "distracting": 0.1}
        old_score = self._activity.get("alignment_score", 0.5) or 0.5
        new_score = _CAT_SCORES.get(new_cat, 0.5)

        # Update our local record
        self._activity["category"] = new_cat
        self._activity["alignment_score"] = new_score

        # Persist: update the activity everywhere in DB
        app_name = self._activity.get("app_name", "")
        window_title = self._activity.get("window_title", "")
        self._backend.db.update_activities_retroactively(
            app_name, window_title, new_cat, new_score
        )

        # Store as a correction for future classification
        intent = self._backend.intent_engine.get_active()
        intent_desc = intent.description if intent else ""
        self._backend.feedback_loop.store_correction(
            app_name=self._activity.get("app_name", ""),
            title_hint=self._activity.get("window_title", "")[:40],
            old_category=old_cat,
            new_category=new_cat,
            old_score=old_score,
            new_score=new_score,
            intent_desc=intent_desc,
        )
        
        # Fire signal to cause a full UI refresh
        self.correction_made.emit()


# ---------------------------------------------------------------------------
# Main activity panel
# ---------------------------------------------------------------------------


class ActivityPanel(QWidget):
    """Activity log + timeline chart with correction support."""

    def __init__(self, backend: "FocusFlowApp", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._backend = backend

        outer = QVBoxLayout(self)
        outer.setContentsMargins(48, 32, 48, 16)
        outer.setSpacing(0)

        # ---- Main card ----
        self._card = GlassCard(self, radius=20, padding=0)
        card_lay = self._card.inner_layout
        card_lay.setContentsMargins(28, 20, 28, 24)
        card_lay.setSpacing(0)

        # ---- Header row ----
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)

        brand = QLabel("ACTIVITY LOG")
        brand.setStyleSheet(
            "font-size: 12px; font-weight: 300; letter-spacing: 3px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        header_row.addWidget(brand)
        header_row.addStretch()

        self._count_badge = QLabel("0 events")
        self._count_badge.setStyleSheet(
            "font-size: 11px; font-weight: 300; letter-spacing: 1px; "
            "color: #A0A0A0; background: transparent; "
            "border: 1px solid rgba(255,255,255,0.10); "
            "border-radius: 2px; padding: 4px 14px;"
        )
        header_row.addWidget(self._count_badge)
        card_lay.addLayout(header_row)
        card_lay.addSpacing(16)

        # ---- Legend row ----
        legend_row = QHBoxLayout()
        legend_row.setContentsMargins(0, 0, 0, 0)
        legend_row.setSpacing(16)
        for cat, color in CATEGORY_COLORS.items():
            dot = QLabel(cat.replace('_', ' ').upper())
            dot.setStyleSheet(
                f"font-size: 11px; font-weight: 300; color: {color}; background: transparent;"
            )
            legend_row.addWidget(dot)
        legend_row.addStretch()

        hint = QLabel("click category to correct")
        hint.setStyleSheet(
            f"font-size: 10px; font-style: italic; color: {TEXT_DIM}; "
            "background: transparent;"
        )
        legend_row.addWidget(hint)
        card_lay.addLayout(legend_row)
        card_lay.addSpacing(12)

        # ---- Timeline bar ----
        self._timeline = _TimelineBar()
        card_lay.addWidget(self._timeline)
        card_lay.addSpacing(16)

        # ---- Column headers ----
        col_header = QHBoxLayout()
        col_header.setContentsMargins(12, 0, 12, 0)
        col_header.setSpacing(12)

        h_time = QLabel("TIME")
        h_time.setFixedWidth(72)
        h_time.setStyleSheet(
            f"font-size: 10px; font-weight: 700; letter-spacing: 2px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        col_header.addWidget(h_time)

        h_app = QLabel("APPLICATION")
        h_app.setStyleSheet(
            f"font-size: 10px; font-weight: 700; letter-spacing: 2px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        col_header.addWidget(h_app, 1)

        h_score = QLabel("SCORE")
        h_score.setFixedWidth(48)
        h_score.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h_score.setStyleSheet(
            f"font-size: 10px; font-weight: 700; letter-spacing: 2px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        col_header.addWidget(h_score)

        h_cat = QLabel("STATUS")
        h_cat.setFixedWidth(100)
        h_cat.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h_cat.setStyleSheet(
            f"font-size: 10px; font-weight: 700; letter-spacing: 2px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        col_header.addWidget(h_cat)

        card_lay.addLayout(col_header)
        card_lay.addSpacing(4)

        # ---- Scrollable activity list ----
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollBar:vertical {"
            "  background: rgba(255,255,255,0.03); width: 6px; border-radius: 3px;"
            "}"
            "QScrollBar::handle:vertical {"
            "  background: rgba(255,255,255,0.10); border-radius: 3px; min-height: 30px;"
            "}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )

        self._list_widget = QWidget()
        self._list_layout = QVBoxLayout(self._list_widget)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(2)
        self._list_layout.addStretch()

        self._scroll.setWidget(self._list_widget)
        card_lay.addWidget(self._scroll, 1)

        outer.addWidget(self._card, 1)

        # ---- Refresh timer ----
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh)
        self._refresh_timer.start(3000)

        self._last_count = -1  # track changes to avoid full rebuild

    # ------------------------------------------------------------------
    # Refresh
    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        from focusflow.backend.database import Database
        from focusflow.backend.main import FocusFlowApp

        backend: FocusFlowApp = self._backend  # type: ignore[assignment]
        db: Database = backend.db
        # Check paused state from dashboard
        mainwin = self.parent()
        paused = False
        # Defensive: walk up to find dashboard if needed
        for _ in range(3):
            if hasattr(mainwin, '_dashboard'):
                paused = getattr(mainwin._dashboard, '_paused', False)
                break
            if hasattr(mainwin, 'parent'):
                mainwin = mainwin.parent()
        if paused:
            self._timeline.set_live(False)
            return

        intent = db.get_active_intent()
        if intent is None:
            if self._last_count != 0:
                self._clear_list()
                self._timeline.set_segments([])
                self._timeline.set_live(False)
                self._count_badge.setText("no session")
                self._last_count = 0
            return

        session_id = db.get_active_session_id(intent.id)  # type: ignore[arg-type]
        if session_id is None:
            return

        rows = db.get_session_activities(session_id)
        if not rows:
            return

        # Only rebuild if count changed
        if len(rows) != self._last_count:
            self._last_count = len(rows)
            self._rebuild_list(rows)
            self._rebuild_timeline(rows)
            self._count_badge.setText(f"{len(rows)} events")
        self._timeline.set_live(True)

    def _clear_list(self) -> None:
        while self._list_layout.count() > 1:  # keep the stretch
            item = self._list_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

    def _rebuild_list(self, rows: list[dict]) -> None:
        self._clear_list()
        
        # Aggregate contiguous events with the same app and title to hide the 10-second polling spam
        aggregated = []
        for row in rows:
            if not aggregated:
                aggregated.append(row)
                continue
            
            last = aggregated[-1]
            if (
                last.get("app_name") == row.get("app_name") 
                and last.get("window_title") == row.get("window_title")
                and last.get("category") == row.get("category")
            ):
                # Optionally extend an "end time" here, but for list display we just skip the duplicate
                continue
            
            aggregated.append(row)

        # Show most recent first
        for row in reversed(aggregated):
            w = _ActivityRow(row, self._backend)
            # Wire up the update glitch fix
            w.correction_made.connect(self.on_correction_applied)
            
            # Insert before the stretch
            self._list_layout.insertWidget(self._list_layout.count() - 1, w)

    def _rebuild_timeline(self, rows: list[dict]) -> None:
        segments: list[dict] = []
        for i, row in enumerate(rows):
            ts = row["timestamp"]
            cat = row.get("category", "neutral") or "neutral"
            app = row.get("app_name", "")
            end = rows[i + 1]["timestamp"] if i + 1 < len(rows) else time.time()

            if (
                segments
                and segments[-1]["category"] == cat
                and segments[-1]["app"] == app
            ):
                segments[-1]["end"] = end
            else:
                segments.append(
                    {"start": ts, "end": end, "category": cat, "app": app}
                )

        self._timeline.set_segments(segments)
        self._timeline.set_session_start(rows[0]["timestamp"])
        self._timeline.set_live(True)

    # ------------------------------------------------------------------
    # Signal slots
    # ------------------------------------------------------------------

    def on_new_activity(self) -> None:
        """Called when a new activity is logged — force refresh."""
        self._last_count = -1  # force rebuild
        self._refresh()
        
    def on_correction_applied(self) -> None:
        """Called by _ActivityRow.correction_made signal. Force a total UI re-fetch."""
        self._last_count = -1  # force rebuild immediately
        self._refresh()
