"""Focus Mode dashboard — the main "home" screen.

Timer-centric view inside a dark glassmorphic card with 3 states:
  - IDLE:     intent input + duration picker → Start Session
  - ACTIVE:   countdown timer + pause/resume + end session
  - COMPLETE: session summary → extend / new session / done
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .styles.aurora import (
    TEXT_DIM,
    TEXT_SECONDARY,
)
from .components.glass_card import GlassCard
from .components.circular_timer import CircularProgressTimer

# Shared button styles
_PRIMARY_BTN = (
    "QPushButton {"
    "  background: #ffffff;"
    "  border: 1px solid #ffffff;"
    "  border-radius: 2px;"
    "  font-size: 14px; font-weight: 500;"
    "  color: #000000;"
    "}"
    "QPushButton:hover {"
    "  background: #e6e6e6;"
    "  border-color: #e6e6e6;"
    "}"
)
_GHOST_BTN = (
    "QPushButton {"
    "  background: transparent;"
    "  border: 1px solid rgba(255,255,255,0.10);"
    "  border-radius: 2px;"
    "  font-size: 14px; font-weight: 300;"
    "  color: rgba(255,255,255,0.60);"
    "}"
    "QPushButton:hover {"
    "  border-color: rgba(255,255,255,0.20);"
    "  color: rgba(255,255,255,0.87);"
    "}"
)
_DESTRUCTIVE_BTN = (
    "QPushButton {"
    "  background: transparent;"
    "  border: 1px solid rgba(255,255,255,0.38);"
    "  border-radius: 2px;"
    "  font-size: 14px; font-weight: 500;"
    "  color: rgba(255,255,255,0.87);"
    "}"
    "QPushButton:hover {"
    "  background: #ef4444;"
    "  border-color: #ef4444;"
    "  color: #ffffff;"
    "}"
)

_DUR_INPUT_STYLE = (
    "QLineEdit {"
    "  background: transparent;"
    "  border: none;"
    "  border-bottom: 1px solid rgba(255,255,255,0.20);"
    "  font-family: ui-monospace, monospace;"
    "  font-size: 28px; font-weight: 300;"
    "  color: rgba(255,255,255,0.87);"
    "  padding: 8px 4px;"
    "}"
    "QLineEdit:focus {"
    "  border-color: rgba(255,255,255,0.87);"
    "}"
)


# ---------------------------------------------------------------------------
# Main dashboard widget
# ---------------------------------------------------------------------------


class FocusDashboard(QWidget):
    """Timer-centric home screen with idle / active / complete states."""

    def __init__(self, backend: object, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._backend = backend
        self._paused = False
        self._pause_start: float = 0.0
        self._total_paused: float = 0.0
        self._timer_finished = False
        self._last_live_app: str = "Awaiting activity..."
        self._last_live_score: float = 0.0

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

        brand = QLabel("◇  FOCUSFLOW")
        brand.setStyleSheet(
            "font-size: 12px; font-weight: 600; letter-spacing: 3px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        header_row.addWidget(brand)
        header_row.addStretch()

        self._status_badge = QLabel("SYSTEM PAUSED")
        self._status_badge.setObjectName("statusBadge")
        self._status_badge.setStyleSheet(
            "font-size: 11px; font-weight: 300; letter-spacing: 1px; "
            "color: #A0A0A0; background: transparent; "
            "border: 1px solid rgba(255,255,255,0.10); "
            "border-radius: 2px; padding: 4px 14px;"
        )
        header_row.addWidget(self._status_badge)
        card_lay.addLayout(header_row)
        card_lay.addSpacing(40)

        # ==================================================================
        # STATE 1 — Idle: intent input + editable duration
        # ==================================================================
        self._idle_container = QWidget()
        idle_lay = QVBoxLayout(self._idle_container)
        idle_lay.setContentsMargins(0, 0, 0, 0)
        idle_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_lay.setSpacing(16)

        # ---- Mini Daily Analytics Row ----
        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        
        self._idle_score_lbl = self._create_mini_stat_box("Focus Score", "0%")
        stats_row.addWidget(self._idle_score_lbl)
        
        self._idle_time_lbl = self._create_mini_stat_box("Focused Time", "0m")
        stats_row.addWidget(self._idle_time_lbl)

        self._idle_active_lbl = self._create_mini_stat_box("Active Time", "0m")
        stats_row.addWidget(self._idle_active_lbl)
        
        idle_lay.addLayout(stats_row)
        idle_lay.addSpacing(32)
        # ----------------------------------

        idle_prompt = QLabel("What do you want to focus on?")
        idle_prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_prompt.setStyleSheet(
            f"font-size: 18px; font-weight: 100; color: {TEXT_SECONDARY}; "
            "background: transparent;"
        )
        idle_lay.addWidget(idle_prompt)

        self._intent_input = QLineEdit()
        self._intent_input.setObjectName("intentInput")
        self._intent_input.setPlaceholderText(
            "e.g. Write Documentation for API"
        )
        self._intent_input.setFixedWidth(420)
        self._intent_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._intent_input.returnPressed.connect(self._on_submit_intent)
        idle_lay.addWidget(
            self._intent_input, alignment=Qt.AlignmentFlag.AlignCenter
        )

        idle_lay.addSpacing(8)

        # Duration: editable number + "minutes" label
        dur_label = QLabel("SESSION DURATION")
        dur_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dur_label.setStyleSheet(
            f"font-size: 10px; font-weight: 700; letter-spacing: 2px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        idle_lay.addWidget(dur_label, alignment=Qt.AlignmentFlag.AlignCenter)

        dur_row = QVBoxLayout() # Stack input and unit vertically
        dur_row.setSpacing(2)
        dur_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._dur_input = QLineEdit("25")
        self._dur_input.setFixedSize(80, 52)
        self._dur_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._dur_input.setValidator(QIntValidator(1, 999))
        self._dur_input.setStyleSheet(_DUR_INPUT_STYLE)
        dur_row.addWidget(self._dur_input, alignment=Qt.AlignmentFlag.AlignCenter)

        dur_unit = QLabel("minutes")
        dur_unit.setAlignment(Qt.AlignmentFlag.AlignCenter) # Center the minutes label
        dur_unit.setStyleSheet(
            f"font-size: 12px; font-weight: 100; color: {TEXT_DIM}; background: transparent;"
        )
        dur_row.addWidget(dur_unit, alignment=Qt.AlignmentFlag.AlignCenter)

        idle_lay.addLayout(dur_row)
        idle_lay.addSpacing(24)

        self._start_btn = QPushButton("START SESSION")
        self._start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_btn.setFixedSize(160, 44)
        self._start_btn.setStyleSheet(_PRIMARY_BTN)
        self._start_btn.clicked.connect(self._on_submit_intent)
        idle_lay.addWidget(
            self._start_btn, alignment=Qt.AlignmentFlag.AlignCenter
        )

        card_lay.addWidget(self._idle_container)

        # ==================================================================
        # STATE 2 — Active: timer + pause + end
        # ==================================================================
        self._active_container = QWidget()
        self._active_container.hide()
        active_lay = QVBoxLayout(self._active_container)
        active_lay.setContentsMargins(0, 0, 0, 0)
        active_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        active_lay.setSpacing(0)

        # Task name
        self._task_label = QLabel("")
        self._task_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._task_label.setStyleSheet(
            f"font-size: 16px; font-weight: 300; letter-spacing: 1px; color: {TEXT_SECONDARY}; "
            "background: transparent;"
        )
        active_lay.addWidget(self._task_label)
        active_lay.addSpacing(24)

        # Big circular countdown timer
        self._timer_display = CircularProgressTimer()
        active_lay.addWidget(self._timer_display, alignment=Qt.AlignmentFlag.AlignCenter)
        active_lay.addSpacing(16)

        # Live "Working On" Data
        self._live_app_label = QLabel("Analyzing...")
        self._live_app_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._live_app_label.setStyleSheet(
            f"font-size: 12px; font-weight: 100; color: {TEXT_DIM}; background: transparent;"
        )
        active_lay.addWidget(self._live_app_label)
        active_lay.addSpacing(32)

        # Button row: Pause / End
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._pause_btn = QPushButton("PAUSE")
        self._pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pause_btn.setFixedSize(150, 44)
        self._pause_btn.setStyleSheet(_GHOST_BTN)
        self._pause_btn.clicked.connect(self._on_toggle_pause)
        btn_row.addWidget(self._pause_btn)

        self._end_btn = QPushButton("END SESSION")
        self._end_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._end_btn.setFixedSize(150, 44)
        self._end_btn.setStyleSheet(_DESTRUCTIVE_BTN)
        self._end_btn.clicked.connect(self._on_stop_intent)
        btn_row.addWidget(self._end_btn)

        active_lay.addLayout(btn_row)

        card_lay.addWidget(self._active_container)

        # ==================================================================
        # STATE 3 — Complete: summary + actions
        # ==================================================================
        self._complete_container = QWidget()
        self._complete_container.hide()
        complete_lay = QVBoxLayout(self._complete_container)
        complete_lay.setContentsMargins(0, 0, 0, 0)
        complete_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        complete_lay.setSpacing(0)

        done_icon = QLabel("STATUS: COMPLETE")
        done_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        done_icon.setStyleSheet(
            "font-size: 20px; font-weight: 300; letter-spacing: 2px; color: #FFFFFF; background: transparent;"
        )
        complete_lay.addWidget(done_icon)
        complete_lay.addSpacing(8)

        done_title = QLabel("Session Complete")
        done_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        done_title.setStyleSheet(
            "font-size: 24px; font-weight: 300; color: #A0A0A0; "
            "background: transparent;"
        )
        complete_lay.addWidget(done_title)
        complete_lay.addSpacing(4)

        self._done_task_label = QLabel("")
        self._done_task_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._done_task_label.setStyleSheet(
            f"font-size: 14px; color: {TEXT_DIM}; background: transparent;"
        )
        complete_lay.addWidget(self._done_task_label)
        complete_lay.addSpacing(4)

        self._done_stats = QLabel("")
        self._done_stats.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._done_stats.setStyleSheet(
            f"font-size: 13px; color: {TEXT_SECONDARY}; background: transparent;"
        )
        complete_lay.addWidget(self._done_stats)
        complete_lay.addSpacing(24)

        # Action buttons
        done_btns = QHBoxLayout()
        done_btns.setSpacing(12)
        done_btns.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._extend_btn = QPushButton("+5 min")
        self._extend_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._extend_btn.setFixedSize(120, 44)
        self._extend_btn.setStyleSheet(_GHOST_BTN)
        self._extend_btn.clicked.connect(self._on_extend)
        done_btns.addWidget(self._extend_btn)

        self._new_btn = QPushButton("New Session")
        self._new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_btn.setFixedSize(140, 44)
        self._new_btn.setStyleSheet(_PRIMARY_BTN)
        self._new_btn.clicked.connect(self._on_new_session)
        done_btns.addWidget(self._new_btn)

        self._finish_btn = QPushButton("Done")
        self._finish_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._finish_btn.setFixedSize(100, 44)
        self._finish_btn.setStyleSheet(_GHOST_BTN)
        self._finish_btn.clicked.connect(self._on_finish)
        done_btns.addWidget(self._finish_btn)

        complete_lay.addLayout(done_btns)

        card_lay.addWidget(self._complete_container)

        # Spacer to fill remaining space
        card_lay.addStretch()

        outer.addWidget(self._card, 1)

        # ---- Refresh timers ----
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh)
        self._refresh_timer.start(1000)

        self._idle_stats_timer = QTimer(self)
        self._idle_stats_timer.timeout.connect(self._refresh_idle_stats)
        self._idle_stats_timer.start(10000) # Every 10 seconds
        self._refresh_idle_stats()

    # ------------------------------------------------------------------
    # Intent interaction
    # ------------------------------------------------------------------

    def _get_duration(self) -> int:
        """Read duration from the input, default 25."""
        text = self._dur_input.text().strip()
        if text.isdigit() and int(text) > 0:
            return int(text)
        return 25

    def _on_submit_intent(self) -> None:
        text = self._intent_input.text().strip()
        if not text:
            return
        from focusflow.backend.main import FocusFlowApp
        backend: FocusFlowApp = self._backend  # type: ignore[assignment]
        backend._start_intent(text, duration_override=self._get_duration())
        self._intent_input.clear()
        self._paused = False
        self._pause_start = 0.0
        self._total_paused = 0.0
        self._timer_finished = False
        self._refresh()

    def _on_toggle_pause(self) -> None:
        """Pause / resume the timer.  This is purely UI-side — the intent
        stays 'active' in the database so the activity monitor keeps
        tracking.  We just stop counting down."""
        if self._paused:
            # Resume
            self._paused = False
            if self._pause_start > 0:
                self._total_paused += time.time() - self._pause_start
                self._pause_start = 0.0
            self._pause_btn.setText("PAUSE")
            self._pause_btn.setStyleSheet(_GHOST_BTN)
        else:
            # Pause
            self._paused = True
            self._pause_start = time.time()
            self._pause_btn.setText("RESUME")
            self._pause_btn.setStyleSheet(_PRIMARY_BTN)
        self._refresh()

    def _on_stop_intent(self) -> None:
        from focusflow.backend.main import FocusFlowApp
        backend: FocusFlowApp = self._backend  # type: ignore[assignment]
        backend._complete_active()
        self._paused = False
        self._total_paused = 0.0
        self._timer_finished = False
        self._refresh()

    def _on_extend(self) -> None:
        """Add 5 more minutes to the current session."""
        from focusflow.backend.main import FocusFlowApp
        backend: FocusFlowApp = self._backend  # type: ignore[assignment]
        intent = backend.intent_engine.get_active()
        if intent and intent.id is not None:
            new_dur = intent.duration_minutes + 5
            backend.db.update_intent_duration(intent.id, new_dur)
            self._timer_finished = False
            self._complete_container.hide()
            self._active_container.show()
            self._refresh()

    def _on_new_session(self) -> None:
        """Finish current session and go back to idle."""
        from focusflow.backend.main import FocusFlowApp
        backend: FocusFlowApp = self._backend  # type: ignore[assignment]
        backend._complete_active()
        self._timer_finished = False
        self._paused = False
        self._total_paused = 0.0
        self._show_idle()

    def _on_finish(self) -> None:
        """Complete and go back to idle."""
        from focusflow.backend.main import FocusFlowApp
        backend: FocusFlowApp = self._backend  # type: ignore[assignment]
        backend._complete_active()
        self._timer_finished = False
        self._paused = False
        self._total_paused = 0.0
        self._show_idle()

    # ------------------------------------------------------------------
    # State transitions
    # ------------------------------------------------------------------

    def _show_idle(self) -> None:
        self._idle_container.show()
        self._active_container.hide()
        self._complete_container.hide()
        self._set_badge("PAUSED", "#A0A0A0", "transparent", "rgba(255,255,255,0.10)")
        self._idle_stats_timer.start(10000)
        self._refresh_idle_stats()

    def _show_active(self) -> None:
        self._idle_stats_timer.stop()
        self._idle_container.hide()
        self._active_container.show()
        self._complete_container.hide()
        if self._paused:
            self._set_badge("PAUSED", "rgba(255,255,255,0.60)", "transparent", "rgba(255,255,255,0.20)")
        else:
            self._set_badge("ACTIVE", "rgba(255,255,255,0.87)", "transparent", "rgba(255,255,255,0.38)")

    def _show_complete(self, intent: object) -> None:
        self._idle_stats_timer.stop()
        self._idle_container.hide()
        self._active_container.hide()
        self._complete_container.show()
        self._set_badge("COMPLETE", "#FFFFFF", "transparent", "rgba(255,255,255,0.20)")

        if intent is not None:
            desc = getattr(intent, "description", "")
            dur = getattr(intent, "duration_minutes", 0)
            self._done_task_label.setText(f'"{desc}"')
            worked = dur - (self._total_paused / 60)
            self._done_stats.setText(
                f"{dur} min session  •  {self._total_paused / 60:.0f} min paused  •  "
                f"{max(0, worked):.0f} min focused"
            )

    def _set_badge(self, text: str, color: str, bg: str, border: str) -> None:
        self._status_badge.setText(text)
        self._status_badge.setStyleSheet(
            "font-size: 11px; font-weight: 300; letter-spacing: 1px; "
            f"color: {color}; background: {bg}; "
            f"border: 1px solid {border}; "
            "border-radius: 2px; padding: 4px 14px;"
        )

    # ------------------------------------------------------------------
    # Refresh
    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        from focusflow.backend.main import FocusFlowApp
        backend: FocusFlowApp = self._backend  # type: ignore[assignment]
        intent = backend.intent_engine.get_active()

        if intent is None:
            if self._timer_finished:
                return  # stay on complete screen
            self._show_idle()
            return

        self._show_active()
        self._task_label.setText(f'"{intent.description}"')

        # Calculate remaining time (accounting for paused time)
        elapsed_s = time.time() - intent.created_at
        paused_now = self._total_paused
        if self._paused and self._pause_start > 0:
            paused_now += time.time() - self._pause_start
        active_s = elapsed_s - paused_now
        remaining_s = max(0, intent.duration_minutes * 60 - active_s)

        mins = int(remaining_s) // 60
        secs = int(remaining_s) % 60
        timer_text = f"{mins:02d}:{secs:02d}"

        # Timer color changes: normal → amber (< 5 min) → red (< 1 min)
        if remaining_s <= 0:
            color_hex = "#ef4444"  # Red
        elif remaining_s < 60:
            color_hex = "#ffffff"  # Solid White
        elif remaining_s < 300:
            color_hex = "#DDFFFFFF" # 87% White
        else:
            color_hex = "#99FFFFFF" # 60% White

        progress = remaining_s / (intent.duration_minutes * 60) if intent.duration_minutes > 0 else 0.0
        self._timer_display.set_state(progress, timer_text, color_hex)

        # Update Live App UI
        score_pct = int(self._last_live_score * 100)
        self._live_app_label.setText(f"Active Window: {self._last_live_app} ({score_pct}%)")

        # Timer finished → end session and show complete screen
        if remaining_s <= 0 and not self._timer_finished:
            self._timer_finished = True
            # Accumulate final pause
            if self._paused and self._pause_start > 0:
                self._total_paused += time.time() - self._pause_start
                self._pause_start = 0.0
                self._paused = False
            # End session in backend (stops activity logging and nudges)
            from focusflow.backend.main import FocusFlowApp
            backend: FocusFlowApp = self._backend  # type: ignore[assignment]
            backend._complete_active()
            self._show_complete(intent)

    # ------------------------------------------------------------------
    # Signal slots
    # ------------------------------------------------------------------

    def on_new_activity(
        self, event: object, classification: object, intent: object
    ) -> None:
        """Slot for activity_classified signal."""
        # Update the live metrics
        app_name = getattr(event, "app_name", "Unknown")
        score = getattr(classification, "alignment_score", 0.0)
        self._last_live_app = app_name
        self._last_live_score = score
        self._refresh()
        
        # Also refresh idle stats silently if the user is looking at the dashboard without a timer running
        if not self._active_container.isVisible():
            self._refresh_idle_stats()

    def on_session_changed(self, intent: object) -> None:
        """Slot for session_changed signal."""
        self._refresh()

    def _create_mini_stat_box(self, title: str, default_val: str) -> QLabel:
        box = QWidget()
        box.setStyleSheet(
            "background: rgba(255,255,255,0.02); "
            "border: 1px solid rgba(255,255,255,0.05); "
            "border-radius: 8px;"
        )
        box.setFixedSize(130, 70)
        lay = QVBoxLayout(box)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setContentsMargins(0, 8, 0, 8)
        
        val_lbl = QLabel(default_val)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        val_lbl.setStyleSheet(
            "font-size: 20px; font-weight: 300; color: rgba(255,255,255,0.87); "
            "background: transparent; border: none;"
        )
        lay.addWidget(val_lbl)
        
        title_lbl = QLabel(title)
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setStyleSheet(
            f"font-size: 9px; font-weight: 600; letter-spacing: 1px; "
            f"color: {TEXT_DIM}; background: transparent; border: none;"
        )
        lay.addWidget(title_lbl)
        
        box.val_lbl = val_lbl # type: ignore
        return box

    def _refresh_idle_stats(self) -> None:
        """Pull the day's stats and render them above the intent input."""
        from focusflow.backend.database import Database
        db: Database = self._backend.db # type: ignore
        
        now = time.time()
        start_of_day = now - (now % 86400)
        
        summary = db.get_daily_summary(start_of_day, now)
        if not summary or summary.get("total_activities", 0) == 0:
            self._idle_score_lbl.val_lbl.setText("0%")
            self._idle_time_lbl.val_lbl.setText("0m")
            self._idle_active_lbl.val_lbl.setText("0m")
            return
            
        total = summary["total_activities"]
        on_task = summary["on_task"] or 0
        avg_score = summary["avg_score"] or 0.0
        
        sec_per_activity = 10
        total_time_m = (total * sec_per_activity) // 60
        focus_time_m = (on_task * sec_per_activity) // 60
        
        self._idle_score_lbl.val_lbl.setText(f"{avg_score:.0%}")
        self._idle_time_lbl.val_lbl.setText(f"{focus_time_m}m")
        self._idle_active_lbl.val_lbl.setText(f"{total_time_m}m")
