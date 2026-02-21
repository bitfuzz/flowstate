"""Toast notification widget.

Slides in from the top-right of the parent, auto-dismisses after a
configurable duration.  Used for feedback confirmations and status
messages.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QTimer,
    Qt,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from ..styles.aurora import TEXT_PRIMARY, TEXT_SECONDARY


class Toast(QFrame):
    """Auto-dismissing toast notification."""

    def __init__(
        self,
        message: str,
        parent: QWidget | None = None,
        *,
        duration_ms: int = 3000,
        icon: str = "✓",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        self.setFixedHeight(44)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(8)

        icon_lbl = QLabel(icon)
        icon_lbl.setStyleSheet(f"color: #06B6D4; font-size: 16px;")
        layout.addWidget(icon_lbl)

        msg_lbl = QLabel(message)
        msg_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 13px;")
        layout.addWidget(msg_lbl)
        layout.addStretch()

        # Slide-in animation
        self._anim = QPropertyAnimation(self, b"pos")
        self._anim.setDuration(300)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        QTimer.singleShot(duration_ms, self._dismiss)

    def show_at(self, parent: QWidget) -> None:
        """Position and animate into view at the top-right of *parent*."""
        self.setParent(parent)
        self.adjustSize()
        w = max(self.sizeHint().width(), 220)
        self.setFixedWidth(w)

        start = QPoint(parent.width() - w - 16, -50)
        end = QPoint(parent.width() - w - 16, 16)

        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self.move(start)
        self.show()
        self._anim.start()

    def _dismiss(self) -> None:
        """Slide out and close."""
        if not self.parent():
            self.close()
            return
        parent = self.parent()
        end = QPoint(self.x(), -self.height() - 10)
        anim = QPropertyAnimation(self, b"pos")
        anim.setDuration(250)
        anim.setEasingCurve(QEasingCurve.Type.InCubic)
        anim.setStartValue(self.pos())
        anim.setEndValue(end)
        anim.finished.connect(self.close)
        anim.start()
        self._exit_anim = anim  # prevent GC
