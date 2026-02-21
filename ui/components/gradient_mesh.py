"""Animated gradient mesh background.

Renders three soft radial-gradient blobs that drift slowly across the
widget, creating the Aurora "living background" effect.  Runs at 60 fps
via a QTimer and uses QPainter with radial gradients.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QRadialGradient, QImage
from PySide6.QtWidgets import QWidget

from ..styles.aurora import PURPLE_1, PURPLE_2, PURPLE_3, BASE_BG, ANIMATION_FPS


class _GradientNode:
    """A single drifting gradient blob."""

    def __init__(
        self,
        color: str,
        cx: float,
        cy: float,
        radius: float,
        speed_x: float,
        speed_y: float,
        opacity: float = 0.25,
    ) -> None:
        self.color = QColor(color)
        self.cx = cx  # normalised 0..1
        self.cy = cy
        self.radius = radius
        self.speed_x = speed_x
        self.speed_y = speed_y
        self.opacity = opacity

    def pos_at(self, t: float, w: float, h: float) -> QPointF:
        """Return the centre position at time *t* (seconds) in pixels."""
        x = (self.cx + math.sin(t * self.speed_x) * 0.15) * w
        y = (self.cy + math.cos(t * self.speed_y) * 0.15) * h
        return QPointF(x, y)


class GradientMesh(QWidget):
    """Full-widget animated gradient background."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setObjectName("gradientMesh")

        self._nodes = [
            _GradientNode(PURPLE_1, 0.2, 0.3, 0.45, 0.3, 0.2, 0.20),
            _GradientNode(PURPLE_2, 0.7, 0.5, 0.50, 0.2, 0.35, 0.18),
            _GradientNode(PURPLE_3, 0.5, 0.8, 0.40, 0.25, 0.15, 0.15),
        ]

        self._start = time.monotonic()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self._timer.start(1000 // ANIMATION_FPS)

    def paintEvent(self, event: object) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        if w < 1 or h < 1:
            return

        # Downscale ratio for a massive Gaussian blur effect.
        # Drawing tiny gradients and upscaling with bilinear filtering 
        # eliminates the 'plastic' sharp gradient rings natively without box artifacts.
        scale = 0.05
        sw, sh = max(1, int(w * scale)), max(1, int(h * scale))

        img = QImage(sw, sh, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(BASE_BG))

        ip = QPainter(img)
        ip.setRenderHint(QPainter.RenderHint.Antialiasing)

        t = time.monotonic() - self._start
        swf, shf = float(sw), float(sh)

        for node in self._nodes:
            centre = node.pos_at(t, swf, shf)
            # Increase apparent radius slightly to compensate for heavy blurring
            radius = node.radius * max(swf, shf) * 1.5

            grad = QRadialGradient(centre, radius)
            c = QColor(node.color)
            c.setAlphaF(node.opacity)
            grad.setColorAt(0.0, c)
            c2 = QColor(node.color)
            c2.setAlphaF(0.0)
            grad.setColorAt(1.0, c2)

            ip.setBrush(grad)
            ip.setPen(Qt.PenStyle.NoPen)
            ip.drawEllipse(centre, radius, radius)

        ip.end()

        # Render the tiny image stretched over the entire widget, creating a true blur
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(self.rect(), img)
        p.end()

    def stop(self) -> None:
        """Stop the animation timer."""
        self._timer.stop()
