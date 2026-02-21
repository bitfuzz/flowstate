"""Noise overlay component for the film-grain aesthetic.

Dynamically generates a tiled noise texture using PySide6's QImage
to avoid depending on external asset files or native libraries.
"""

import random
from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

class NoiseOverlay(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setObjectName("noiseOverlay")
        self._noise_pixmap = self._generate_noise_texture(128) # 128x128 tile is enough for grain

    def _generate_noise_texture(self, size: int) -> QPixmap:
        """Generate a seamless grayscale alpha noise tile."""
        img = QImage(size, size, QImage.Format.Format_ARGB32)
        for y in range(size):
            for x in range(size):
                # Subtle monochromatic grain
                val = random.randint(230, 255)
                alpha = random.randint(5, 25)
                img.setPixelColor(x, y, QColor(val, val, val, alpha))
        return QPixmap.fromImage(img)

    def paintEvent(self, event: object) -> None:
        """Tile the noise pattern across the widget."""
        if self._noise_pixmap.isNull():
            return
        p = QPainter(self)
        p.drawTiledPixmap(self.rect(), self._noise_pixmap)
        p.end()
