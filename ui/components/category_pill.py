"""Category pill — coloured chip indicating classification category.

Usage:
    pill = CategoryPill("on_task")
    pill = CategoryPill("distracting")
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

from ..styles.aurora import CATEGORY_COLORS


class CategoryPill(QLabel):
    """Small rounded chip coloured by category."""

    def __init__(
        self,
        category: str = "neutral",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_category(category)

    def set_category(self, category: str) -> None:
        """Update the displayed category and colour."""
        self._category = category
        self.setText(category.replace("_", " "))
        self.setObjectName(f"pill_{category}")
        # Force style refresh
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    @property
    def category(self) -> str:
        return self._category
