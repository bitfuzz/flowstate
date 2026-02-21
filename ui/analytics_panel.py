"""Analytics panel \u2014 high-level daily insights and app usage stats.

Shows total focus time, session counts, a breakdown of categorization
percentages, and a list of the top active applications for the day.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .styles.aurora import (
    CATEGORY_COLORS,
    TEXT_DIM,
    TEXT_SECONDARY,
)
from .components.glass_card import GlassCard

if TYPE_CHECKING:
    from focusflow.backend.main import FocusFlowApp


class AnalyticsPanel(QWidget):
    """Daily analytics and application usage insights."""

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

        brand = QLabel("ANALYTICS REPORT")
        brand.setStyleSheet(
            "font-size: 12px; font-weight: 300; letter-spacing: 3px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        header_row.addWidget(brand)
        header_row.addStretch()

        self._date_badge = QLabel("Today")
        self._date_badge.setStyleSheet(
            "font-size: 11px; font-weight: 300; letter-spacing: 1px; "
            "color: #A0A0A0; background: transparent; "
            "border: 1px solid rgba(255,255,255,0.10); "
            "border-radius: 2px; padding: 4px 14px;"
        )
        header_row.addWidget(self._date_badge)
        card_lay.addLayout(header_row)
        card_lay.addSpacing(24)

        # ---- Top Stats Row ----
        stats_row = QHBoxLayout()
        stats_row.setSpacing(16)
        
        self._focus_score_label = self._create_stat_box("Focus Score", "0%")
        stats_row.addWidget(self._focus_score_label)
        
        self._focus_time_label = self._create_stat_box("Focused Time", "0m")
        stats_row.addWidget(self._focus_time_label)

        self._active_time_label = self._create_stat_box("Active Time", "0m")
        stats_row.addWidget(self._active_time_label)
        
        card_lay.addLayout(stats_row)
        card_lay.addSpacing(24)

        # ---- Category Breakdown Bar ----
        cat_title = QLabel("TIME DISTRIBUTION")
        cat_title.setStyleSheet(
            f"font-size: 10px; font-weight: 700; letter-spacing: 2px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        card_lay.addWidget(cat_title)
        card_lay.addSpacing(8)

        self._breakdown_bar = _CategoryBreakdownBar()
        card_lay.addWidget(self._breakdown_bar)
        
        self._breakdown_labels = QLabel("")
        self._breakdown_labels.setStyleSheet(
            f"font-size: 11px; color: {TEXT_SECONDARY}; background: transparent;"
        )
        card_lay.addWidget(self._breakdown_labels)
        card_lay.addSpacing(24)

        # ---- Top Apps List ----
        apps_title = QLabel("TOP APPLICATIONS")
        apps_title.setStyleSheet(
            f"font-size: 10px; font-weight: 700; letter-spacing: 2px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        card_lay.addWidget(apps_title)
        card_lay.addSpacing(8)

        # Column Headers
        col_header = QHBoxLayout()
        col_header.setContentsMargins(12, 0, 12, 0)
        col_header.setSpacing(12)

        h_app = QLabel("APPLICATION")
        h_app.setStyleSheet(
            f"font-size: 10px; font-weight: 700; letter-spacing: 2px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        col_header.addWidget(h_app, 1)

        h_time = QLabel("TIME SPENT")
        h_time.setFixedWidth(80)
        h_time.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h_time.setStyleSheet(
            f"font-size: 10px; font-weight: 700; letter-spacing: 2px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        col_header.addWidget(h_time)

        card_lay.addLayout(col_header)
        card_lay.addSpacing(4)

        # Scrollable list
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
        self._refresh_timer.start(5000)
        self._refresh()

    def _create_stat_box(self, title: str, default_val: str) -> QLabel:
        box = QWidget()
        box.setStyleSheet(
            "background: rgba(255,255,255,0.02); "
            "border: 1px solid rgba(255,255,255,0.05); "
            "border-radius: 8px;"
        )
        lay = QVBoxLayout(box)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        val_lbl = QLabel(default_val)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        val_lbl.setStyleSheet(
            "font-size: 28px; font-weight: 300; color: rgba(255,255,255,0.87); "
            "background: transparent; border: none;"
        )
        lay.addWidget(val_lbl)
        
        title_lbl = QLabel(title)
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setStyleSheet(
            f"font-size: 11px; font-weight: 600; letter-spacing: 1px; "
            f"color: {TEXT_DIM}; background: transparent; border: none;"
        )
        lay.addWidget(title_lbl)
        
        # Store a dynamic property to let us find the value label easily
        box.val_lbl = val_lbl # type: ignore
        return box

    def _refresh(self) -> None:
        from focusflow.backend.database import Database
        db: Database = self._backend.db # type: ignore
        
        # Get start of today
        now = time.time()
        start_of_day = now - (now % 86400) # Quick approx, better with datetime but fine for polling MVP
        
        summary = db.get_daily_summary(start_of_day, now)
        if not summary or summary.get("total_activities", 0) == 0:
            return
            
        total = summary["total_activities"]
        on_task = summary["on_task"] or 0
        related = summary["related"] or 0
        neutral = summary["neutral"] or 0
        distracting = summary["distracting"] or 0
        avg_score = summary["avg_score"] or 0.0
        
        # Assume each activity corresponds to 10 seconds (based on polling rate)
        # In a production app, we would sum actual timestamps deltas
        sec_per_activity = 10
        total_time_m = (total * sec_per_activity) // 60
        focus_time_m = (on_task * sec_per_activity) // 60
        
        self._focus_score_label.val_lbl.setText(f"{avg_score:.0%}")
        self._focus_time_label.val_lbl.setText(f"{focus_time_m}m")
        self._active_time_label.val_lbl.setText(f"{total_time_m}m")

        self._breakdown_bar.set_distribution(on_task, related, neutral, distracting)
        
        # Breakdown labels
        p_on = on_task / total
        p_dist = distracting / total
        self._breakdown_labels.setText(
            f"Focus: {p_on:.0%}  •  Distracting: {p_dist:.0%}"
        )

        # Update Top Apps List
        self._clear_list()
        top_apps = db.get_top_apps_in_range(start_of_day, now, limit=15)
        for app in top_apps:
            # app_name, category, count
            time_m = (app["count"] * sec_per_activity) // 60
            if time_m <= 0:
                time_m = 1 # Show at least 1 min
                
            w = _AppStatRow(app["app_name"], app["category"], time_m)
            self._list_layout.insertWidget(self._list_layout.count() - 1, w)

    def _clear_list(self) -> None:
        while self._list_layout.count() > 1:
            item = self._list_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()


# ---------------------------------------------------------------------------
# Custom UI Elements
# ---------------------------------------------------------------------------

class _CategoryBreakdownBar(QWidget):
    """A multi-colored horizontal stacked bar chart."""
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(8)
        self._distribution = [1, 0, 0, 0] # on, rel, neut, dist

    def set_distribution(self, on: int, rel: int, neut: int, dist: int) -> None:
        total = on + rel + neut + dist
        if total == 0:
            return
        self._distribution = [on/total, rel/total, neut/total, dist/total]
        self.update()

    def paintEvent(self, event: object) -> None: # noqa: N802
        from PySide6.QtGui import QPainter, QColor
        from PySide6.QtCore import QRectF
        
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        w = float(self.width())
        h = float(self.height())
        
        colors = [
            CATEGORY_COLORS["on_task"],
            CATEGORY_COLORS["related"],
            CATEGORY_COLORS["neutral"],
            CATEGORY_COLORS["distracting"]
        ]
        
        current_x = 0.0
        for i, pct in enumerate(self._distribution):
            width = w * pct
            if width > 0:
                p.setBrush(QColor(colors[i]))
                p.setPen(Qt.PenStyle.NoPen)
                # Ensure no gaps by slightly overlapping or rounding safely
                p.drawRect(QRectF(current_x, 0, width + 0.5, h))
                current_x += width
                
        p.end()

class _AppStatRow(QWidget):
    """One row in the top apps list."""
    def __init__(self, app_name: str, primary_category: str, minutes: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(36)
        
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(12)
        
        # Color dot indicator
        color = CATEGORY_COLORS.get(primary_category, CATEGORY_COLORS["neutral"])
        dot = QLabel("\u25cf")
        dot.setStyleSheet(f"color: {color}; font-size: 14px; background: transparent;")
        row.addWidget(dot)

        # Name
        name_lbl = QLabel(app_name.replace(".exe", ""))
        name_lbl.setStyleSheet(
            f"font-size: 13px; color: {TEXT_SECONDARY}; background: transparent;"
        )
        row.addWidget(name_lbl, 1)

        # Time
        time_lbl = QLabel(f"{minutes}m")
        time_lbl.setFixedWidth(80)
        time_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        time_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 600; font-family: 'JetBrains Mono', monospace; "
            f"color: rgba(255,255,255,0.87); background: transparent;"
        )
        row.addWidget(time_lbl)
