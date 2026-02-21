"""Settings panel — configuration UI.

Redesigned to match the two-column layout:
  - Left:  AI Intelligence (Model, Host inputs)
  - Right: Intervention Thresholds (sliders with labels)
  - Header: 'CONFIGURATION' + 'SYSTEM PAUSED' badge
"""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .styles.aurora import TEXT_DIM, TEXT_SECONDARY
from .components.glass_card import GlassCard


_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"


class SettingsPanel(QWidget):
    """Settings / preferences screen - two-column layout inside a card."""

    def __init__(self, config: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._config = config

        outer = QVBoxLayout(self)
        outer.setContentsMargins(48, 32, 48, 16)
        outer.setSpacing(0)

        # ---- Main card ----
        card = GlassCard(self, radius=20, padding=0)
        card_lay = card.inner_layout
        card_lay.setContentsMargins(28, 20, 28, 24)
        card_lay.setSpacing(0)

        # ---- Header row ----
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)

        brand = QLabel("\u2699  CONFIGURATION")
        brand.setStyleSheet(
            "font-size: 12px; font-weight: 600; letter-spacing: 3px; "
            f"color: {TEXT_DIM}; background: transparent;"
        )
        header_row.addWidget(brand)
        header_row.addStretch()

        status_badge = QLabel("SYSTEM PAUSED")
        status_badge.setStyleSheet(
            "font-size: 11px; font-weight: 600; letter-spacing: 1px; "
            "color: #F8FAFC; background: rgba(255,255,255,0.06); "
            "border: 1px solid rgba(255,255,255,0.18); "
            "border-radius: 12px; padding: 4px 14px;"
        )
        header_row.addWidget(status_badge)
        card_lay.addLayout(header_row)
        card_lay.addSpacing(32)

        # ---- Two-column body ----
        columns = QHBoxLayout()
        columns.setSpacing(48)

        # ===== Left column: AI Intelligence =====
        left = QVBoxLayout()
        left.setSpacing(16)

        ai_title = QLabel("AI Intelligence")
        ai_title.setStyleSheet(
            f"font-size: 14px; font-weight: 600; color: {TEXT_SECONDARY}; "
            "background: transparent;"
        )
        left.addWidget(ai_title)

        ollama_cfg = config.get("ollama", {})

        self._model_input = self._make_dark_input(
            f"Model: {ollama_cfg.get('model', 'qwen3:0.6b')}"
        )
        left.addWidget(self._model_input)

        self._host_input = self._make_dark_input(
            f"Host: {ollama_cfg.get('host', 'localhost:11434')}"
        )
        left.addWidget(self._host_input)

        left.addStretch()
        columns.addLayout(left, 1)

        # ===== Right column: Intervention Thresholds =====
        right = QVBoxLayout()
        right.setSpacing(20)

        interv_title = QLabel("Intervention Thresholds")
        interv_title.setStyleSheet(
            f"font-size: 14px; font-weight: 600; color: {TEXT_SECONDARY}; "
            "background: transparent;"
        )
        right.addWidget(interv_title)

        interv_cfg = config.get("intervention", {})

        # Gentle Nudge slider
        gentle_val = interv_cfg.get("gentle_threshold_seconds", 10)
        self._gentle_row, self._gentle_value_lbl = self._make_slider_row(
            "Gentle Nudge", gentle_val, 5, 120, "s"
        )
        right.addLayout(self._gentle_row)

        # Firm Stop slider
        firm_val = interv_cfg.get("firm_threshold_minutes", 1) * 60
        self._firm_row, self._firm_value_lbl = self._make_slider_row(
            "Firm Stop", firm_val, 10, 300, "s"
        )
        right.addLayout(self._firm_row)

        right.addStretch()
        columns.addLayout(right, 1)

        card_lay.addLayout(columns, 1)

        # ---- Auto-save on change ----
        for slider in self.findChildren(QSlider):
            slider.valueChanged.connect(self._auto_save)

        outer.addWidget(card, 1)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _make_dark_input(text: str) -> QLineEdit:
        inp = QLineEdit(text)
        inp.setStyleSheet(
            "QLineEdit {"
            "  background: rgba(255,255,255,0.03);"
            "  border: 1px solid rgba(255,255,255,0.06);"
            "  border-radius: 12px;"
            "  padding: 14px 18px;"
            "  font-size: 14px; font-family: 'JetBrains Mono', 'Consolas', monospace;"
            "  color: #F8FAFC;"
            "}"
            "QLineEdit:focus {"
            "  border-color: rgba(91,33,182,0.50);"
            "}"
        )
        return inp

    def _make_slider_row(
        self, label: str, value: int, lo: int, hi: int, suffix: str
    ) -> tuple:
        row = QVBoxLayout()
        row.setSpacing(6)

        label_row = QHBoxLayout()
        name = QLabel(label)
        name.setStyleSheet(
            f"font-size: 13px; color: {TEXT_SECONDARY}; background: transparent;"
        )
        label_row.addWidget(name)
        label_row.addStretch()

        value_lbl = QLabel(f"{value}{suffix}")
        value_lbl.setStyleSheet(
            f"font-size: 13px; color: {TEXT_SECONDARY}; background: transparent;"
        )
        label_row.addWidget(value_lbl)
        row.addLayout(label_row)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(lo, hi)
        slider.setValue(value)
        slider.setObjectName("thresholdSlider")
        slider.valueChanged.connect(
            lambda v, lbl=value_lbl, s=suffix: lbl.setText(f"{v}{s}")
        )
        row.addWidget(slider)

        return row, value_lbl

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------

    def _auto_save(self) -> None:
        model_text = self._model_input.text()
        host_text = self._host_input.text()

        model = model_text.replace("Model: ", "").strip()
        host = host_text.replace("Host: ", "").strip()

        sliders = self.findChildren(QSlider)
        gentle_val = sliders[0].value() if len(sliders) > 0 else 10
        firm_val = sliders[1].value() if len(sliders) > 1 else 60

        self._config["ollama"] = {
            "host": host if host.startswith("http") else f"http://{host}",
            "model": model,
            "timeout_seconds": self._config.get("ollama", {}).get(
                "timeout_seconds", 10
            ),
        }
        self._config["intervention"] = {
            "gentle_threshold_seconds": gentle_val,
            "firm_threshold_minutes": max(1, firm_val // 60),
            "strong_threshold_minutes": self._config.get("intervention", {}).get(
                "strong_threshold_minutes", 10
            ),
            "min_nudge_interval_minutes": self._config.get("intervention", {}).get(
                "min_nudge_interval_minutes", 3
            ),
        }
        try:
            with open(_CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self._config, f, indent=2)
        except Exception:
            pass
