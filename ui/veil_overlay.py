"""The Veil — full-screen focus-check overlay.

A clean, immersive full-screen overlay with a large gradient card
that gently tells the user they've drifted off task.  Design:
  - Dark background
  - Large rounded card with purple→magenta gradient (nearly full screen)
  - Centered: "FOCUS CHECK" badge, "Distraction Detected" heading,
    detail line, vertically stacked buttons
  - Fade-in entrance, auto-dismiss after 30 s

Uses Qt.WindowDoesNotAcceptFocus so it doesn't steal keyboard focus.
"""

from __future__ import annotations

import random
import time

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .styles.aurora import (
    CATEGORY_COLORS,
    NUDGE_COLORS,
)

# ---------------------------------------------------------------------------
# Full-screen translucent overlay — no card, edge-to-edge
# ---------------------------------------------------------------------------


class VeilOverlay(QWidget):
    """Full-screen focus-check overlay."""

    dismissed = Signal()
    correction_requested = Signal(str, str, float)

    _AUTO_DISMISS_MS = 30_000

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("veilOverlay")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self._show_time: float = 0.0
        self._app_name = ""
        self._category = ""
        self._score = 0.0
        self._level = "gentle"
        self._noise_tile: QImage | None = None  # cached grain texture

        self._build_ui()

        self._auto_timer = QTimer(self)
        self._auto_timer.setSingleShot(True)
        self._auto_timer.timeout.connect(self._on_dismiss)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Transparent container that sits inside the painted card area
        self._content = QWidget(self)
        self._content.setStyleSheet("background: transparent;")

        lay = QVBoxLayout(self._content)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(0)

        # "FOCUS CHECK" badge
        self._badge = QLabel("FOCUS CHECK")
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge.setStyleSheet(
            "font-size: 11px; font-weight: 500; letter-spacing: 4px; "
            "color: rgba(255,255,255,0.38); background: transparent;"
        )
        lay.addWidget(self._badge)
        lay.addSpacing(16)

        # Large heading
        self._heading = QLabel("Distraction Detected")
        self._heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._heading.setStyleSheet(
            "font-size: 38px; font-weight: 300; letter-spacing: 2px; color: rgba(255,255,255,0.87); "
            "background: transparent;"
        )
        lay.addWidget(self._heading)
        lay.addSpacing(12)

        # Detail line
        self._detail = QLabel("")
        self._detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._detail.setWordWrap(True)
        self._detail.setStyleSheet(
            "font-size: 15px; color: rgba(255,255,255,0.60); "
            "background: transparent;"
        )
        lay.addWidget(self._detail)
        lay.addSpacing(40)

        # "I'm back on task" pill button
        self._dismiss_btn = QPushButton("I'm back on task")
        self._dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._dismiss_btn.setFixedSize(220, 46)
        self._dismiss_btn.setStyleSheet(
            "QPushButton {"
            "  background: #ffffff;"
            "  border: 1px solid #ffffff;"
            "  border-radius: 2px;"
            "  font-size: 14px; font-weight: 500;"
            "  color: #000000;"
            "  padding: 0 24px;"
            "}"
            "QPushButton:hover {"
            "  background: #e6e6e6;"
            "  border-color: #e6e6e6;"
            "}"
        )
        self._dismiss_btn.clicked.connect(self._on_dismiss)
        lay.addWidget(self._dismiss_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(14)

        # "Correct this" text link
        self._correct_btn = QLabel("Correct this")
        self._correct_btn.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._correct_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._correct_btn.setStyleSheet(
            "font-size: 13px; color: rgba(255,255,255,0.38); "
            "background: transparent;"
        )
        self._correct_btn.mousePressEvent = lambda _e: self._on_correct()
        lay.addWidget(self._correct_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        root.addWidget(self._content)

        # Fade animation
        self._fade_anim = QPropertyAnimation(self, b"windowOpacity")
        self._fade_anim.setDuration(500)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def resizeEvent(self, event: object) -> None:  # noqa: N802
        """Content fills the entire screen."""
        self._content.setGeometry(0, 0, self.width(), self.height())

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def show_nudge(
        self, level: str, app_name: str, category: str,
        score: float, reasoning: str, intent_desc: str,
    ) -> None:
        self._app_name = app_name
        self._category = category
        self._score = score
        self._level = level
        self._show_time = time.monotonic()

        # Heading changes by level
        headings = {
            "gentle": "Distraction Detected",
            "firm": "Still Off Track",
            "strong": "Focus Lost",
        }
        self._heading.setText(headings.get(level, headings["gentle"]))

        # Detail
        self._detail.setText(
            f"{app_name} is currently taking {score:.0%} of your attention."
        )

        # Full-screen
        screen = QApplication.primaryScreen()
        if screen:
            self.setGeometry(screen.geometry())

        self.setWindowOpacity(0.0)
        self.show()
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()

        self._auto_timer.start(self._AUTO_DISMISS_MS)

    # ------------------------------------------------------------------
    # Painting — glassmorphism translucent (see-through + gradient)
    # ------------------------------------------------------------------

    def paintEvent(self, event: object) -> None:  # noqa: N802
        w = self.width()
        h = self.height()
        if w < 1 or h < 1:
            return

        # Paint to a 16-bit-per-channel QImage for smooth, banding-free gradients
        img = QImage(w, h, QImage.Format.Format_RGBA64_Premultiplied)
        img.fill(QColor(0, 0, 0, 0))

        ip = QPainter(img)
        ip.setRenderHint(QPainter.RenderHint.Antialiasing)
        ip.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        ip.setPen(Qt.PenStyle.NoPen)

        wf = float(w)
        hf = float(h)
        full = img.rect()

        # 1) Translucent base — near black, ~60% opacity
        ip.fillRect(full, QColor(9, 9, 11, 153))

        # 2) Diagonal gradient overlay — #09090b
        grad = QLinearGradient(QPointF(0, 0), QPointF(wf, hf))
        grad.setColorAt(0.00, QColor(9, 9, 11, 200))
        grad.setColorAt(0.40, QColor(9, 9, 11, 250))
        grad.setColorAt(0.70, QColor(9, 9, 11, 255))
        grad.setColorAt(1.00, QColor(9, 9, 11, 255))
        ip.setBrush(QBrush(grad))
        ip.drawRect(full)

        # 3) Central radial glow — subtle white bloom behind text
        bloom = QRadialGradient(
            QPointF(wf * 0.5, hf * 0.42), max(wf, hf) * 0.45,
        )
        bloom.setColorAt(0.0, QColor(255, 255, 255, 10))
        bloom.setColorAt(0.3, QColor(255, 255, 255, 5))
        bloom.setColorAt(0.6, QColor(9, 9, 11, 12))
        bloom.setColorAt(1.0, QColor(0, 0, 0, 0))
        ip.setBrush(QBrush(bloom))
        ip.drawRect(full)

        # 4) Top-left specular highlight — frosted glass reflection
        spec = QRadialGradient(
            QPointF(wf * 0.25, hf * 0.12), max(wf, hf) * 0.40,
        )
        spec.setColorAt(0.0, QColor(255, 255, 255, 18))
        spec.setColorAt(0.25, QColor(255, 255, 255, 8))
        spec.setColorAt(0.5, QColor(255, 255, 255, 2))
        spec.setColorAt(1.0, QColor(255, 255, 255, 0))
        ip.setBrush(QBrush(spec))
        ip.drawRect(full)

        # 5) Bottom-right warm accent (white)
        accent = QRadialGradient(
            QPointF(wf * 0.78, hf * 0.82), max(wf, hf) * 0.35,
        )
        accent.setColorAt(0.0, QColor(255, 255, 255, 8))
        accent.setColorAt(0.4, QColor(255, 255, 255, 4))
        accent.setColorAt(1.0, QColor(0, 0, 0, 0))
        ip.setBrush(QBrush(accent))
        ip.drawRect(full)

        # 6) Subtle edge darkening (soft vignette)
        vig = QRadialGradient(QPointF(wf * 0.5, hf * 0.5),
                              (wf * wf + hf * hf) ** 0.5 * 0.5)
        vig.setColorAt(0.0, QColor(0, 0, 0, 0))
        vig.setColorAt(0.6, QColor(0, 0, 0, 0))
        vig.setColorAt(0.85, QColor(2, 2, 4, 40))
        vig.setColorAt(1.0, QColor(2, 2, 4, 80))
        ip.setBrush(QBrush(vig))
        ip.drawRect(full)

        # 7) iOS-style frosted glass grain — dense fine uniform noise
        if self._noise_tile is None or self._noise_tile.width() != w:
            self._noise_tile = self._make_noise_tile(w, h)
        ip.setOpacity(0.16)
        ip.drawImage(0, 0, self._noise_tile)
        ip.setOpacity(1.0)

        # 8) Glass rim — thin luminous border along all edges
        rim_pen = QPen(QColor(255, 255, 255, 18))
        rim_pen.setWidthF(1.0)
        ip.setPen(rim_pen)
        ip.setBrush(Qt.BrushStyle.NoBrush)
        ip.drawRect(full.adjusted(0, 0, -1, -1))

        ip.end()

        # Composite the high-depth image onto the widget
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(0, 0, img)
        p.end()

    @staticmethod
    def _make_noise_tile(w: int, h: int) -> QImage:
        """iOS-style frosted glass grain: dense, fine, uniform luminance noise.

        Uses raw byte buffer for speed (~2M pixels in <50ms vs seconds with
        per-pixel setPixelColor).
        """
        tile = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        rng = random.Random(42)  # deterministic — no flicker on repaint
        alpha = 45
        # Build raw ARGB32 premultiplied byte array
        pixels = bytearray(w * h * 4)
        pa = alpha / 255.0  # premultiply factor
        for i in range(0, len(pixels), 4):
            v = rng.randint(0, 255)
            pv = int(v * pa)  # premultiplied value
            # BGRA byte order on little-endian (Windows)
            pixels[i] = pv      # B
            pixels[i + 1] = pv  # G
            pixels[i + 2] = pv  # R
            pixels[i + 3] = alpha  # A
        # Copy bytes into QImage
        raw = bytes(pixels)
        for y in range(h):
            offset = y * w * 4
            row = raw[offset:offset + w * 4]
            # scanLine returns a memoryview we can write to
            dest = tile.scanLine(y)
            dest[:len(row)] = row
        return tile

    # ------------------------------------------------------------------
    # Handlers
    # ------------------------------------------------------------------

    def _on_dismiss(self) -> None:
        self._auto_timer.stop()
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self._after_fade_out)
        self._fade_anim.start()

    def _after_fade_out(self) -> None:
        self._fade_anim.finished.disconnect(self._after_fade_out)
        self.hide()
        self.dismissed.emit()

    def _on_correct(self) -> None:
        self.correction_requested.emit(self._app_name, self._category, self._score)
        self._on_dismiss()
