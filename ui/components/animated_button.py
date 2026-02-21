"""Animated buttons — CyanPillButton and GhostButton.

CyanPillButton: Primary action — filled cyan gradient, dark text.
GhostButton:    Secondary action — transparent with subtle border.

Both use a spring-physics-inspired scale animation on press/release.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QSize,
    Qt,
    Property,
)
from PySide6.QtGui import QTransform
from PySide6.QtWidgets import QPushButton, QGraphicsScale, QWidget


class _AnimatedButton(QPushButton):
    """Base class with press/release scale animation."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._scale_factor = 1.0

        self._anim = QPropertyAnimation(self, b"_animScale")
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutBack)

    # Custom property for smooth scale
    def _get_scale(self) -> float:
        return self._scale_factor

    def _set_scale(self, v: float) -> None:
        self._scale_factor = v
        # Use transform to scale from centre
        t = QTransform()
        cx, cy = self.width() / 2, self.height() / 2
        t.translate(cx, cy)
        t.scale(v, v)
        t.translate(-cx, -cy)
        self.update()

    _animScale = Property(float, _get_scale, _set_scale)

    def mousePressEvent(self, event: object) -> None:  # noqa: N802
        self._anim.stop()
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.93)
        self._anim.start()
        super().mousePressEvent(event)  # type: ignore[arg-type]

    def mouseReleaseEvent(self, event: object) -> None:  # noqa: N802
        self._anim.stop()
        self._anim.setStartValue(0.93)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().mouseReleaseEvent(event)  # type: ignore[arg-type]


class CyanPillButton(_AnimatedButton):
    """Primary action button — filled cyan pill shape."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("cyanPill")
        self.setMinimumHeight(32)


class GhostButton(_AnimatedButton):
    """Secondary action button — transparent with border."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("ghostBtn")
        self.setMinimumHeight(32)
