"""Glassmorphism card container.

A QFrame with translucent background, subtle border, and rounded
corners — the building block for every panel in the Aurora UI.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QVBoxLayout, QWidget

from ..styles.aurora import RADIUS_LG, SPACING_MD


class GlassCard(QFrame):
    """Reusable glassmorphism container."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        radius: int = RADIUS_LG,
        padding: int = SPACING_MD,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("glassCard")
        self.setFrameShape(QFrame.Shape.NoFrame)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(padding, padding, padding, padding)
        self._layout.setSpacing(SPACING_MD)

        # border-radius is set via QSS; override here if non-default
        if radius != RADIUS_LG:
            self.setStyleSheet(
                f"QFrame#glassCard {{ border-radius: {radius}px; }}"
            )

    @property
    def inner_layout(self) -> QVBoxLayout:
        return self._layout

    def add_widget(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)

    def add_stretch(self, stretch: int = 1) -> None:
        self._layout.addStretch(stretch)
