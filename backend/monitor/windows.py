"""Windows foreground-window monitor using SetWinEventHook (ctypes).

Fully event-driven — zero polling.  Runs a Win32 message pump on a
dedicated daemon thread.  The callback reference is stored as an
instance attribute to prevent garbage collection.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import os
import threading
import time
from typing import Any, Optional

from ..models import WindowEvent
from .base import ActivityCallback, ActivityMonitor

logger = logging.getLogger(__name__)

# Win32 constants
EVENT_SYSTEM_FOREGROUND = 0x0003
WINEVENT_OUTOFCONTEXT = 0x0000
WM_QUIT = 0x0012
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

user32 = ctypes.windll.user32  # type: ignore[attr-defined]
kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

# Callback type for SetWinEventHook
WINEVENTPROC = ctypes.WINFUNCTYPE(
    None,           # return
    wt.HANDLE,      # hWinEventHook
    wt.DWORD,       # event
    wt.HWND,        # hwnd
    ctypes.c_long,  # idObject
    ctypes.c_long,  # idChild
    wt.DWORD,       # dwEventThread
    wt.DWORD,       # dwmsEventTime
)

# Browser process names (lowercase) for heuristic detection
_BROWSERS = frozenset({
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "arc.exe",
})

# System/shell processes to ignore — these are OS navigation, not real app usage
_IGNORED_PROCESSES = frozenset({
    "explorer.exe",           # taskbar, file explorer, alt-tab
    "searchhost.exe",         # Windows search
    "searchui.exe",           # Windows search (older)
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "textinputhost.exe",      # emoji picker, touch keyboard
    "lockapp.exe",
    "applicationframehost.exe",  # UWP app frame (transient)
    "systemsettings.exe",
    "taskmgr.exe",
    "gamebar.exe",
    "gamebarftserver.exe",
})


def _get_window_title(hwnd: int) -> str:
    """Return the window title for *hwnd*, or empty string."""
    length = user32.GetWindowTextLengthW(hwnd)
    if length == 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _get_process_name(pid: int) -> str:
    """Return the executable name for *pid* via QueryFullProcessImageNameW."""
    if pid == 0:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wt.DWORD(512)
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        if ok:
            # Return just the filename portion
            return os.path.basename(buf.value)
        return ""
    finally:
        kernel32.CloseHandle(handle)


class WindowsMonitor(ActivityMonitor):
    """Event-driven foreground-window monitor for Windows."""

    def __init__(self) -> None:
        self._callback: ActivityCallback | None = None
        self._hook: int | None = None
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        # Must store the C callback reference to prevent GC
        self._c_callback: Any = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self, callback: ActivityCallback) -> None:
        if self._thread is not None:
            raise RuntimeError("Monitor already running")
        self._callback = callback
        self._thread = threading.Thread(target=self._run, daemon=True, name="win-monitor")
        self._thread.start()

    def stop(self) -> None:
        if self._thread_id is not None:
            # Post WM_QUIT to break the message pump
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None
        self._thread_id = None
        self._c_callback = None

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _run(self) -> None:
        """Thread entry: install hook, pump messages, clean up."""
        self._thread_id = kernel32.GetCurrentThreadId()

        # Create the C-level callback and store it to prevent GC
        self._c_callback = WINEVENTPROC(self._win_event_callback)

        self._hook = user32.SetWinEventHook(
            EVENT_SYSTEM_FOREGROUND,
            EVENT_SYSTEM_FOREGROUND,
            0,
            self._c_callback,
            0,
            0,
            WINEVENT_OUTOFCONTEXT,
        )
        if not self._hook:
            logger.error("SetWinEventHook failed")
            return

        logger.info("Windows activity monitor started (thread %s)", self._thread_id)

        # Message pump — blocks until WM_QUIT
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), 0, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        # Clean up
        if self._hook:
            user32.UnhookWinEvent(self._hook)
            self._hook = None
        logger.info("Windows activity monitor stopped")

    def _win_event_callback(
        self,
        hook: int,
        event: int,
        hwnd: int,
        id_object: int,
        id_child: int,
        dw_event_thread: int,
        dwms_event_time: int,
    ) -> None:
        """Called by Windows whenever the foreground window changes."""
        try:
            if not hwnd:
                return

            # Verify this hwnd is actually the current foreground window
            # (guards against stale events from background window activations)
            actual_fg = user32.GetForegroundWindow()
            if actual_fg != hwnd:
                return

            title = _get_window_title(hwnd)
            pid_val = wt.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
            pid = pid_val.value
            app_name = _get_process_name(pid)

            # Skip system/shell processes
            if app_name and app_name.lower() in _IGNORED_PROCESSES:
                return

            is_browser = app_name.lower() in _BROWSERS if app_name else False

            evt = WindowEvent(
                timestamp=time.time(),
                app_name=app_name,
                window_title=title,
                pid=pid,
                is_browser=is_browser,
            )

            if self._callback is not None:
                self._callback(evt)
        except Exception:
            logger.exception("Error in window event callback")
