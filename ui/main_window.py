"""Main window — Aurora UI shell.

Removes the left sidebar in favour of a compact bottom navigation pill.
Content pages (Dashboard, Settings) sit inside a centred glass card
over the animated gradient-mesh background.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .activity_panel import ActivityPanel
from .analytics_panel import AnalyticsPanel
from .components.gradient_mesh import GradientMesh
from .components.toast import Toast
from .focus_dashboard import FocusDashboard
from .settings_panel import SettingsPanel
from .veil_overlay import VeilOverlay
from PySide6.QtWidgets import QGraphicsBlurEffect

if TYPE_CHECKING:
    from focusflow.backend.main import FocusFlowApp

_QSS_PATH = Path(__file__).resolve().parent / "styles" / "aurora.qss"


class MainWindow(QMainWindow):
    """Top-level window for FocusFlow Aurora UI."""

    MIN_W, MIN_H = 900, 640

    def __init__(self, backend: "FocusFlowApp") -> None:
        super().__init__()
        self._backend = backend
        self.setWindowTitle("FocusFlow")
        self.setMinimumSize(self.MIN_W, self.MIN_H)
        self.resize(1060, 720)

        # Load stylesheet
        if _QSS_PATH.exists():
            self.setStyleSheet(_QSS_PATH.read_text(encoding="utf-8"))

        # Central widget container
        central = QWidget()
        central.setObjectName("centralWidget")
        self.setCentralWidget(central)

        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ---- Gradient mesh background (Smooth Radial) ----
        self._mesh = GradientMesh(central)
        self._mesh.lower()

        # ---- Content stack (fills most of the window) ----
        self._stack = QStackedWidget()
        self._stack.setObjectName("contentStack")

        self._dashboard = FocusDashboard(backend)
        self._activity = ActivityPanel(backend)
        self._analytics = AnalyticsPanel(backend)
        self._settings = SettingsPanel(backend.config)

        self._stack.addWidget(self._dashboard)
        self._stack.addWidget(self._activity)
        self._stack.addWidget(self._analytics)
        self._stack.addWidget(self._settings)

        root_layout.addWidget(self._stack, 1)

        # ---- Bottom navigation pill ----
        nav_wrapper = QWidget()
        nav_wrapper.setObjectName("navWrapper")
        nav_wrapper.setFixedHeight(72)
        nav_bar = QHBoxLayout(nav_wrapper)
        nav_bar.setContentsMargins(0, 0, 0, 16)
        nav_bar.setAlignment(Qt.AlignmentFlag.AlignCenter)

        pill = QWidget()
        pill.setObjectName("navPill")
        pill.setFixedSize(224, 48)  # Expanded for 4 buttons (was 172)
        pill_layout = QHBoxLayout(pill)
        pill_layout.setContentsMargins(8, 4, 8, 4)
        pill_layout.setSpacing(4)

        self._btn_group = QButtonGroup(self)
        self._btn_group.setExclusive(True)

        pages = [
            ("HOME", "Home"),
            ("LOGS", "Activity"),
            ("STAT", "Analytics"),
            ("CFG", "Settings"),
        ]

        self._nav_buttons: list[QPushButton] = []
        for icon_char, tooltip in pages:
            btn = QPushButton(icon_char)
            btn.setObjectName("navBtn")
            btn.setCheckable(True)
            btn.setToolTip(tooltip)
            btn.setFixedSize(48, 40)
            btn.setFont(QFont("Segoe UI Symbol", 16))
            pill_layout.addWidget(btn)
            self._btn_group.addButton(btn)
            self._nav_buttons.append(btn)

        nav_bar.addWidget(pill)
        root_layout.addWidget(nav_wrapper)

        # Wire nav buttons to pages
        for i, btn in enumerate(self._nav_buttons):
            btn.clicked.connect(
                lambda checked, idx=i: self._stack.setCurrentIndex(idx)
            )

        # Default to home
        self._nav_buttons[0].setChecked(True)

        # ---- Veil overlay (nudge) ----
        self._veil = VeilOverlay()

        # ---- Wire backend signals to UI ----
        self._connect_signals()

    # ------------------------------------------------------------------
    # Signal wiring
    # ------------------------------------------------------------------

    def _connect_signals(self) -> None:
        signals = self._backend.signals

        # Activity classified → feed + timeline
        signals.activity_classified.connect(self._on_activity)

        # Nudge triggered → show veil overlay
        signals.nudge_triggered.connect(self._on_nudge)

        # Session changed → refresh dashboard
        signals.session_changed.connect(self._on_session_changed)

        # Veil dismissed
        self._veil.dismissed.connect(self._on_veil_dismissed)

        # Veil correction request → feedback loop
        self._veil.correction_requested.connect(self._on_correction_requested)

    # ------------------------------------------------------------------
    # Signal handlers
    # ------------------------------------------------------------------

    def _on_activity(self, event: object, classification: object, intent: object) -> None:
        self._dashboard.on_new_activity(event, classification, intent)
        self._activity.on_new_activity()

    def _on_nudge(self, nudge_level: object, event: object, classification: object) -> None:
        from focusflow.backend.models import NudgeLevel, WindowEvent, ClassificationResult
        level: NudgeLevel = nudge_level  # type: ignore[assignment]
        ev: WindowEvent = event  # type: ignore[assignment]
        cl: ClassificationResult = classification  # type: ignore[assignment]

        intent = self._backend.intent_engine.get_active()
        intent_desc = intent.description if intent else ""

        self._veil.show_nudge(
            level=level.value,
            app_name=ev.app_name,
            category=cl.category,
            score=cl.alignment_score,
            reasoning=cl.reasoning,
            intent_desc=intent_desc,
        )

    def _on_session_changed(self, intent: object) -> None:
        self._dashboard.on_session_changed(intent)
        # When session ends, stop activity timeline live mode
        if intent is None:
            self._activity._timeline.set_live(False)
        else:
            # Pause/resume: check dashboard state
            paused = getattr(self._dashboard, '_paused', False)
            self._activity._timeline.set_live(not paused)

    def _on_veil_dismissed(self) -> None:
        toast = Toast("Welcome back! 💪", self)
        toast.show_at(self)

    def _on_correction_requested(self, app_name: str, old_category: str, old_score: float) -> None:
        """Open a simple correction dialog — for MVP, cycle to "on_task"."""
        # Determine the corrected category (simple toggle for MVP)
        new_cat = "on_task" if old_category != "on_task" else "neutral"
        new_score = 0.9 if new_cat == "on_task" else 0.5

        intent = self._backend.intent_engine.get_active()
        intent_desc = intent.description if intent else ""

        self._backend.feedback_loop.store_correction(
            app_name=app_name,
            title_hint="",  # could be enriched later
            old_category=old_category,
            new_category=new_cat,
            old_score=old_score,
            new_score=new_score,
            intent_desc=intent_desc,
        )

        toast = Toast(f"Learned: {app_name} → {new_cat}", self)
        toast.show_at(self)

    # ------------------------------------------------------------------
    # Resize: keep gradient mesh filling the window
    # ------------------------------------------------------------------

    def resizeEvent(self, event: object) -> None:  # noqa: N802
        super().resizeEvent(event)  # type: ignore[arg-type]
        self._mesh.setGeometry(self.centralWidget().rect())

    def closeEvent(self, event: object) -> None:  # noqa: N802
        self._mesh.stop()
        self._backend.stop()
        super().closeEvent(event)  # type: ignore[arg-type]
