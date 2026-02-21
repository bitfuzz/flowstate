"""Circular progress widget for the active timer view.

Renders a smooth circular progress arc around the countdown text.
"""

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class CircularProgressTimer(QWidget):
    """A circular progress bar with text in the center."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(260, 260)
        
        self._progress: float = 1.0  # 0.0 to 1.0
        self._text: str = "00:00"
        self._color: QColor = QColor("#219ebc")  # Default cerulean
        self._track_color: QColor = QColor(255, 255, 255, 15)  # Faint track

    def set_state(self, progress: float, text: str, color_hex: str) -> None:
        """Update the timer state and request a repaint."""
        self._progress = max(0.0, min(1.0, progress))
        self._text = text
        self._color = QColor(color_hex)
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        thickness = 6.0
        padding = 10.0
        
        rect = QRectF(padding, padding, w - padding * 2, h - padding * 2)

        # 1. Draw background track
        pen_track = QPen(self._track_color)
        pen_track.setWidthF(thickness)
        pen_track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_track)
        p.drawArc(rect, 0, 360 * 16)

        # 2. Draw active progress arc
        pen_progress = QPen(self._color)
        pen_progress.setWidthF(thickness)
        pen_progress.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_progress)
        
        # Qt angles are in 1/16th of a degree. Positive is counter-clockwise.
        # We want to start at 90 degrees (top) and go clockwise (negative angle).
        start_angle = 90 * 16
        span_angle = int(-self._progress * 360 * 16)
        
        # If progress is extremely close to 0, don't draw the arc to avoid dots
        if self._progress > 0.001:
            p.drawArc(rect, start_angle, span_angle)

        # 3. Draw text in the center
        p.setPen(QColor("#DDFFFFFF"))
        font = p.font()
        font.setFamily("ui-monospace, monospace")
        font.setPointSize(56)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)
        
        p.end()
