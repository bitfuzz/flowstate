"""Abstract base class for OS-specific activity monitors."""

from __future__ import annotations

import abc
from typing import Callable

from ..models import WindowEvent

# Callback signature: receives a WindowEvent whenever the foreground changes.
ActivityCallback = Callable[[WindowEvent], None]


class ActivityMonitor(abc.ABC):
    """Platform-agnostic interface for window-change detection."""

    @abc.abstractmethod
    def start(self, callback: ActivityCallback) -> None:
        """Begin monitoring.  *callback* is invoked on every foreground change."""

    @abc.abstractmethod
    def stop(self) -> None:
        """Tear down hooks and stop the monitor thread."""
