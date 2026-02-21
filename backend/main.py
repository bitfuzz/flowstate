"""FocusFlow — main orchestrator.

Entry point for Phase 1.  Ties together all components:
  1. Load config
  2. Initialise database
  3. Validate Ollama connectivity
  4. Start FastAPI server (background thread)
  5. Start Windows activity monitor (background thread)
  6. Run interactive intent loop on the main thread

Usage:
    cd focusflow
    python -m backend.main
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import signal
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal

from .classifier import Classifier, _extract_context
from .database import Database
from .feedback_loop import FeedbackLoop
from .intervention import InterventionEngine
from .intent_engine import IntentEngine
from .models import (
    ClassificationResult,
    Intent,
    IntentStatus,
    IntentType,
    NudgeLevel,
    WindowEvent,
)
from .monitor.windows import WindowsMonitor
from . import server as api_server

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("focusflow")

# ---------------------------------------------------------------------------
# Qt Signals bridge  (thread-safe signal emitter)
# ---------------------------------------------------------------------------

class FocusFlowSignals(QObject):
    """Qt signals emitted by the backend for UI consumption.

    These are thread-safe: emitted from the classify executor thread and
    received on the Qt main thread via queued connections.
    """
    activity_classified = Signal(object, object, object)  # event, classification, intent
    nudge_triggered = Signal(object, object, object)      # nudge_level, event, classification
    session_changed = Signal(object)                       # intent (or None)
    ollama_status = Signal(bool, str)                       # connected, message
    correction_applied = Signal(str, str, float)            # app_name, new_category, new_score


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"


def _load_config() -> dict:
    if _CONFIG_PATH.exists():
        with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    logger.warning("Config file not found at %s — using defaults", _CONFIG_PATH)
    return {}


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

class FocusFlowApp:
    """Top-level application object that wires everything together."""

    def __init__(self) -> None:
        self.config = _load_config()
        self.db = Database()
        self.intent_engine = IntentEngine(self.db)
        self.feedback_loop = FeedbackLoop(self.db)
        self.signals = FocusFlowSignals()

        ollama_cfg = self.config.get("ollama", {})
        self.classifier = Classifier(
            host=ollama_cfg.get("host", "http://localhost:11434"),
            model=ollama_cfg.get("model", "qwen3:0.6b"),
        )

        intervention_cfg = self.config.get("intervention", {})
        self.intervention = InterventionEngine(
            gentle_threshold_seconds=intervention_cfg.get("gentle_threshold_seconds", 30),
            firm_threshold_seconds=intervention_cfg.get("firm_threshold_minutes", 5) * 60
                if "firm_threshold_minutes" in intervention_cfg
                else 300,
            strong_threshold_seconds=intervention_cfg.get("strong_threshold_minutes", 10) * 60
                if "strong_threshold_minutes" in intervention_cfg
                else 600,
            min_nudge_interval_seconds=intervention_cfg.get("min_nudge_interval_minutes", 3) * 60
                if "min_nudge_interval_minutes" in intervention_cfg
                else 180,
        )

        self.monitor = WindowsMonitor()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="classify")
        self._last_event_time: float = 0.0  # monotonic, for debounce
        self._last_event: WindowEvent | None = None  # most recent window event
        self._recheck_interval: float = 10.0  # seconds between re-checks
        self._recheck_timer: threading.Timer | None = None
        self._running = True

    # ------------------------------------------------------------------
    # Start / stop
    # ------------------------------------------------------------------

    def start_services(self) -> bool:
        """Bring up all background components. Returns True on success.

        Does NOT start the REPL — the caller decides whether to run
        the interactive loop (_intent_loop) or a Qt event loop.
        """

        # 1. Validate Ollama
        print("🔗 Connecting to Ollama …")
        if not self.classifier.validate_connection():
            model = self.config.get("ollama", {}).get("model", "qwen3:0.6b")
            msg = (
                f"Cannot reach Ollama or model '{model}' is not pulled.\n"
                f"    Make sure Ollama is running:  ollama serve\n"
                f"    Pull the model:               ollama pull {model}"
            )
            print(f"\n❌  {msg}\n")
            self.signals.ollama_status.emit(False, msg)
            return False
        print("✅ Ollama connected\n")
        self.signals.ollama_status.emit(True, "Connected")

        # 2. API server
        api_server.configure(
            intent_engine=self.intent_engine,
            db=self.db,
        )
        api_server.start_server()

        # 3. Activity monitor
        self.monitor.start(self._on_window_change)
        print("👁  Activity monitor running\n")

        # 4. Periodic re-check timer (re-evaluates even if user stays on same window)
        self._start_recheck_timer()

        return True

    def start(self) -> None:
        """Bring up all background components, then run the interactive loop."""
        if not self.start_services():
            sys.exit(1)
        # 4. Interactive intent loop (main thread — CLI mode)
        self._intent_loop()

    def stop(self) -> None:
        self._running = False
        self._stop_recheck_timer()
        self.monitor.stop()
        api_server.stop_server()
        self._executor.shutdown(wait=False)
        self.db.close()
        logger.info("FocusFlow shut down cleanly")

    # ------------------------------------------------------------------
    # Periodic re-check  (fires even if user stays on same window)
    # ------------------------------------------------------------------

    def _start_recheck_timer(self) -> None:
        if not self._running:
            return
        self._recheck_timer = threading.Timer(self._recheck_interval, self._periodic_recheck)
        self._recheck_timer.daemon = True
        self._recheck_timer.start()

    def _stop_recheck_timer(self) -> None:
        if self._recheck_timer is not None:
            self._recheck_timer.cancel()
            self._recheck_timer = None

    def _periodic_recheck(self) -> None:
        """Re-evaluate the current window even without a switch event.

        This ensures the intervention engine's misalignment streak keeps
        growing when the user stays on a distracting app, so nudges
        escalate properly (gentle → firm → strong).
        """
        if not self._running:
            return
        try:
            if self._last_event is not None and self.intent_engine.get_active() is not None:
                # Build a fresh event with updated timestamp but same window
                refreshed = WindowEvent(
                    timestamp=time.time(),
                    app_name=self._last_event.app_name,
                    window_title=self._last_event.window_title,
                    pid=self._last_event.pid,
                    is_browser=self._last_event.is_browser,
                )
                self._executor.submit(self._process_event, refreshed)
        except Exception:
            logger.exception("Periodic recheck error")
        finally:
            self._start_recheck_timer()

    # ------------------------------------------------------------------
    # Window change callback  (called from monitor thread)
    # ------------------------------------------------------------------

    def _on_window_change(self, event: WindowEvent) -> None:
        """Debounce and submit classification off the monitor thread."""
        now = time.monotonic()
        if now - self._last_event_time < 1.0:
            return  # debounce: skip events within 1 s of last
        self._last_event_time = now
        self._last_event = event  # remember for periodic re-checks

        # Submit to thread pool so we never block the Win32 message pump
        future = self._executor.submit(self._process_event, event)
        future.add_done_callback(self._on_classify_done)

    @staticmethod
    def _on_classify_done(future: object) -> None:
        """Log any exception thrown by _process_event (executor swallows them)."""
        import concurrent.futures as _cf
        f = future  # type: _cf.Future
        try:
            f.result()
        except Exception:
            logger.exception("Classification worker error")

    def _process_event(self, event: WindowEvent) -> None:
        """Classify the event and evaluate intervention (runs in executor)."""
        intent = self.intent_engine.get_active()
        if intent is None:
            return  # no active intent → stay silent

        # Check if identical to the immediate last classified window
        is_duplicate = False
        if (
            getattr(self, "_last_eval_app", None) == event.app_name 
            and getattr(self, "_last_eval_title", None) == event.window_title
            and hasattr(self, "_last_eval_classification")
        ):
            is_duplicate = True
            classification = self._last_eval_classification
        else:
            self._last_eval_app = event.app_name
            self._last_eval_title = event.window_title
            
            # --- Feedback loop: check user corrections before Ollama ---
            override = self.feedback_loop.apply_rules(
                app_name=event.app_name,
                window_title=event.window_title,
                intent_desc=intent.description,
            )
            if override is not None:
                classification = override
            else:
                classification = self.classifier.classify(intent, event)
            self._last_eval_classification = classification

        api_server.update_last_activity(event, classification)

        if not is_duplicate:
            # Log to DB
            session_id = self.db.get_active_session_id(intent.id) if intent.id else None  # type: ignore[arg-type]
            self.db.log_activity(session_id, event, classification)

        # Evaluate intervention (still runs on duplicates to increase time tracker)
        nudge = self.intervention.evaluate(classification)

        # --- Emit Qt signals for UI ---
        if not is_duplicate:
            self.signals.activity_classified.emit(event, classification, intent)
            
        if nudge is not None:
            self.signals.nudge_triggered.emit(nudge, event, classification)

        # Console output — flush=True so it appears even while input() blocks
        if not is_duplicate or nudge is not None:
            ts = time.strftime("%H:%M:%S")
            ctx = _extract_context(event.app_name, event.window_title, event.is_browser)
            label = ctx["app_label"]
            ctitle = ctx["content_title"][:60]
            platform = f" [{ctx['platform']}]" if ctx["platform"] else ""
            score = classification.alignment_score
            cat = classification.category

            if nudge is not None:
                symbol = {
                    NudgeLevel.GENTLE: "🟡",
                    NudgeLevel.FIRM: "🟠",
                    NudgeLevel.STRONG: "🔴",
                }.get(nudge, "⚠")
                print(
                    f"\n  [{ts}] {symbol} NUDGE({nudge.value}): {label}{platform} — \"{ctitle}\" "
                    f"→ {cat} ({score:.2f})  |  Back to: {intent.description}"
                    f"\n         └ {classification.reasoning}",
                    flush=True,
                )
                session_id_nudge = self.db.get_active_session_id(intent.id) if intent.id else None  # type: ignore[arg-type]
                if session_id_nudge is not None:
                    self.db.log_intervention(session_id_nudge, nudge)
            else:
                symbol = "✅" if score >= 0.7 else "➖" if score >= 0.3 else "⚠️"
                print(f"\n  [{ts}] {symbol} {label}{platform} — \"{ctitle}\" → {cat} ({score:.2f})  {classification.reasoning}", flush=True)

    # ------------------------------------------------------------------
    # Interactive intent loop (main thread)
    # ------------------------------------------------------------------

    def _intent_loop(self) -> None:
        """Simple REPL for setting intents from the terminal."""
        _print_help()
        while self._running:
            try:
                raw = input("\nfocusflow> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n👋 Shutting down …")
                break

            if not raw:
                continue

            cmd = raw.lower()
            parts = cmd.split()
            if cmd in ("quit", "exit", "q"):
                break
            elif cmd in ("status", "s"):
                self._print_status()
            elif cmd in ("stop", "done", "complete"):
                self._complete_active()
            elif cmd in ("pause", "p"):
                self._pause_active()
            elif cmd in ("list", "ls", "l"):
                self._list_intents()
            elif parts[0] in ("resume", "r") and len(parts) >= 2:
                self._resume_intent(parts[1])
            elif parts[0] in ("delete", "del", "rm") and len(parts) >= 2:
                self._delete_intent(parts[1])
            elif cmd in ("help", "h", "?"):
                _print_help()
            else:
                self._start_intent(raw)

    def _start_intent(self, raw: str, duration_override: int | None = None) -> None:
        """Parse free-text input into an intent and start a session."""
        # Try to extract duration: "Learn Rust for 50 minutes"
        duration = duration_override or 25
        if duration_override is None:
            match = re.search(r"(\d+)\s*(?:min|minutes|m)\b", raw, re.IGNORECASE)
            if match:
                duration = int(match.group(1))

        # Try to detect intent type from keywords
        lower = raw.lower()
        if any(w in lower for w in ("learn", "study", "tutorial", "course", "read")):
            intent_type = IntentType.LEARNING
        elif any(w in lower for w in ("explore", "research", "browse", "discover")):
            intent_type = IntentType.EXPLORATION
        elif any(w in lower for w in ("email", "slack", "meeting", "review")):
            intent_type = IntentType.SHALLOW_WORK
        else:
            intent_type = IntentType.DEEP_WORK

        intent = self.intent_engine.start_session(
            description=raw,
            intent_type=intent_type,
            duration_minutes=duration,
        )
        self.intervention.reset()
        self.signals.session_changed.emit(intent)
        print(
            f"\n🎯 Intent set: \"{intent.description}\"\n"
            f"   Type: {intent.intent_type.value}  |  Duration: {intent.duration_minutes}m  |  "
            f"Keywords: {', '.join(intent.keywords)}"
        )

    def _print_status(self) -> None:
        intent = self.intent_engine.get_active()
        if intent is None:
            print("  No active intent.")
        else:
            elapsed = time.time() - intent.created_at
            print(
                f"  🎯 \"{intent.description}\" ({intent.intent_type.value})\n"
                f"     Duration target: {intent.duration_minutes}m  |  "
                f"Elapsed: {elapsed / 60:.0f}m"
            )

    def _complete_active(self) -> None:
        intent = self.intent_engine.get_active()
        if intent is None or intent.id is None:
            print("  No active intent to complete.")
            return
        self.intent_engine.complete(intent.id)
        self.intervention.reset()
        self.classifier.clear_cache()
        self.signals.session_changed.emit(None)
        print(f"  ✅ Completed: \"{intent.description}\"")

    def _pause_active(self) -> None:
        intent = self.intent_engine.get_active()
        if intent is None or intent.id is None:
            print("  No active intent to pause.")
            return
        self.intent_engine.pause(intent.id)
        self.intervention.reset()
        self.signals.session_changed.emit(intent)
        print(f"  ⏸  Paused: \"{intent.description}\"  (resume with: resume {intent.id})")

    def _list_intents(self) -> None:
        intents = self.intent_engine.list_recent(10)
        if not intents:
            print("  No intents yet.")
            return
        print("  Recent intents:")
        for i in intents:
            status_icon = {"active": "▶", "paused": "⏸", "completed": "✅"}.get(i.status.value, "?")
            elapsed = (time.time() - i.created_at) / 60
            print(f"    {status_icon} [{i.id}] \"{i.description}\"  ({i.intent_type.value}, {i.duration_minutes}m, {elapsed:.0f}m ago)")
        print("  Use: resume <id> | delete <id>")

    def _resume_intent(self, id_str: str) -> None:
        try:
            intent_id = int(id_str)
        except ValueError:
            print(f"  Invalid ID: {id_str}")
            return
        intent = self.intent_engine.get_by_id(intent_id)
        if intent is None:
            print(f"  Intent #{intent_id} not found.")
            return
        if intent.status == IntentStatus.COMPLETED:
            print(f"  Intent #{intent_id} is completed. Start a new one instead.")
            return
        self.intent_engine.resume(intent_id)
        self.intervention.reset()
        self.signals.session_changed.emit(intent)
        print(f"  ▶ Resumed: \"{intent.description}\"")

    def _delete_intent(self, id_str: str) -> None:
        try:
            intent_id = int(id_str)
        except ValueError:
            print(f"  Invalid ID: {id_str}")
            return
        intent = self.intent_engine.get_by_id(intent_id)
        if intent is None:
            print(f"  Intent #{intent_id} not found.")
            return
        self.intent_engine.delete(intent_id)
        self.intervention.reset()
        print(f"  🗑  Deleted: \"{intent.description}\"")


def _print_help() -> None:
    print(
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "  FocusFlow v0.1  —  Local Focus Assistant\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "  Commands:\n"
        "    <text>          Set a new focus intention\n"
        "                    e.g. \"Learn Rust for 50 minutes\"\n"
        "    status    (s)   Show current intent\n"
        "    list      (ls)  Show recent intents\n"
        "    pause     (p)   Pause current intent\n"
        "    resume <id> (r) Resume a paused intent\n"
        "    stop            Complete current intent\n"
        "    delete <id>     Delete an intent\n"
        "    help      (h)   Show this message\n"
        "    quit      (q)   Exit\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    # Check for --cli flag: if present (or no Qt display), run terminal REPL
    cli_mode = "--cli" in sys.argv

    if cli_mode:
        app = FocusFlowApp()

        def _signal_handler(sig: int, frame: object) -> None:
            print("\n👋 Shutting down …")
            app.stop()
            sys.exit(0)

        signal.signal(signal.SIGINT, _signal_handler)

        try:
            app.start()
        finally:
            app.stop()
    else:
        # Qt GUI mode — import and launch the UI
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QSurfaceFormat
        from PySide6.QtCore import Qt

        # Apply high-quality rendering formats
        fmt = QSurfaceFormat()
        fmt.setSamples(8)
        QSurfaceFormat.setDefaultFormat(fmt)
        
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

        # Ensure focusflow root is importable for sibling-package access
        _root = str(Path(__file__).resolve().parent.parent.parent)
        if _root not in sys.path:
            sys.path.insert(0, _root)

        from focusflow.ui.main_window import MainWindow

        qt_app = QApplication(sys.argv)
        qt_app.setApplicationName("FocusFlow")
        qt_app.setOrganizationName("FocusFlow")

        backend = FocusFlowApp()

        def _signal_handler(sig: int, frame: object) -> None:
            backend.stop()
            qt_app.quit()

        signal.signal(signal.SIGINT, _signal_handler)

        window = MainWindow(backend)
        window.show()

        # Start backend services (Ollama, API, monitor) after Qt is up
        if not backend.start_services():
            sys.exit(1)

        exit_code = qt_app.exec()
        backend.stop()
        sys.exit(exit_code)


if __name__ == "__main__":
    main()
