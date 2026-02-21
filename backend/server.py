"""FastAPI server — internal HTTP API on 127.0.0.1:8765.

Provides endpoints for intent management, status queries, browser tab
events, and nudge responses.  Designed to run in a background daemon
thread via ``start_server()`` / ``stop_server()``.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Optional

import uvicorn
from fastapi import FastAPI, HTTPException

from .models import (
    ClassificationResult,
    IntentCreateRequest,
    IntentCreateResponse,
    IntentType,
    NudgeResponseRequest,
    StatusResponse,
    TabEvent,
    WindowEvent,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# FastAPI app  (components are injected at runtime via ``configure()``)
# ---------------------------------------------------------------------------

app = FastAPI(title="FocusFlow", version="0.1.0")

# Shared state — populated by configure() before the server starts
_state: dict[str, Any] = {
    "intent_engine": None,
    "db": None,
    "last_activity": None,
    "last_classification": None,
    "tab_callback": None,         # callable to handle tab events
}


def configure(
    intent_engine: Any,
    db: Any,
    tab_callback: Any | None = None,
) -> None:
    """Inject runtime dependencies before starting the server."""
    _state["intent_engine"] = intent_engine
    _state["db"] = db
    _state["tab_callback"] = tab_callback


def update_last_activity(event: WindowEvent, classification: ClassificationResult | None) -> None:
    """Called by the main orchestrator after each classification."""
    _state["last_activity"] = event
    _state["last_classification"] = classification


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.post("/intent", response_model=IntentCreateResponse)
def create_intent(req: IntentCreateRequest) -> IntentCreateResponse:
    engine = _state["intent_engine"]
    if engine is None:
        raise HTTPException(503, "Intent engine not ready")
    intent = engine.start_session(
        description=req.description,
        intent_type=req.intent_type,
        duration_minutes=req.duration_minutes,
        keywords=req.keywords,
    )
    return IntentCreateResponse(id=intent.id, status=intent.status.value)  # type: ignore[arg-type]


@app.get("/status", response_model=StatusResponse)
def get_status() -> StatusResponse:
    engine = _state["intent_engine"]
    active = engine.get_active() if engine else None
    return StatusResponse(
        active_intent=active,
        current_activity=_state.get("last_activity"),
        last_classification=_state.get("last_classification"),
    )


@app.post("/tab_change")
def tab_change(tab: TabEvent) -> dict:
    cb = _state.get("tab_callback")
    if cb is not None:
        cb(tab)
    return {"status": "ok"}


@app.post("/nudge_response")
def nudge_response(req: NudgeResponseRequest) -> dict:
    db = _state["db"]
    if db is None:
        raise HTTPException(503, "Database not ready")
    # Log the response (intervention row updated externally in Phase 3)
    logger.info("Nudge response: %s", req.action)
    return {"status": "ok", "action": req.action}


# ---------------------------------------------------------------------------
# Server lifecycle
# ---------------------------------------------------------------------------

_server: uvicorn.Server | None = None
_thread: threading.Thread | None = None


def start_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    """Start the API server in a background daemon thread."""
    global _server, _thread

    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    _server = uvicorn.Server(config)

    _thread = threading.Thread(target=_server.run, daemon=True, name="api-server")
    _thread.start()
    logger.info("API server started on http://%s:%s", host, port)


def stop_server() -> None:
    """Signal the server to shut down gracefully."""
    global _server, _thread
    if _server is not None:
        _server.should_exit = True
    if _thread is not None:
        _thread.join(timeout=3)
        _thread = None
    _server = None
