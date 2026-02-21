"""Pydantic models shared across all FocusFlow components."""

from __future__ import annotations

import time
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class IntentType(str, Enum):
    DEEP_WORK = "deep_work"
    LEARNING = "learning"
    SHALLOW_WORK = "shallow_work"
    EXPLORATION = "exploration"


class IntentStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"


class NudgeLevel(str, Enum):
    GENTLE = "gentle"
    FIRM = "firm"
    STRONG = "strong"


# ---------------------------------------------------------------------------
# Core models
# ---------------------------------------------------------------------------

class Intent(BaseModel):
    id: int | None = None
    description: str
    intent_type: IntentType = IntentType.DEEP_WORK
    keywords: list[str] = Field(default_factory=list)
    duration_minutes: int = 25
    created_at: float = Field(default_factory=time.time)
    status: IntentStatus = IntentStatus.ACTIVE


class WindowEvent(BaseModel):
    timestamp: float = Field(default_factory=time.time)
    app_name: str = ""
    window_title: str = ""
    pid: int = 0
    is_browser: bool = False


class TabEvent(BaseModel):
    timestamp: float = Field(default_factory=time.time)
    browser: str = ""
    url: str = ""
    domain: str = ""
    title: str = ""
    is_productive_hint: bool | None = None


class ClassificationResult(BaseModel):
    alignment_score: float = 0.5
    category: Literal["on_task", "related", "neutral", "distracting"] = "neutral"
    reasoning: str = ""


# ---------------------------------------------------------------------------
# API request / response models
# ---------------------------------------------------------------------------

class IntentCreateRequest(BaseModel):
    description: str
    duration_minutes: int = 25
    intent_type: IntentType = IntentType.DEEP_WORK
    keywords: list[str] = Field(default_factory=list)


class IntentCreateResponse(BaseModel):
    id: int
    status: str


class StatusResponse(BaseModel):
    active_intent: Intent | None = None
    current_activity: WindowEvent | None = None
    last_classification: ClassificationResult | None = None


class NudgeResponseRequest(BaseModel):
    action: Literal["acknowledged", "dismissed", "intent_updated"]
    new_intent_id: int | None = None
