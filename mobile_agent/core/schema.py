"""Core data structures shared across the agent."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal


class ActionType(str, Enum):
    CLICK = "click"
    INPUT = "input"
    SUBMIT = "submit"
    SWIPE = "swipe"
    BACK = "back"
    HOME = "home"
    WAIT = "wait"
    DONE = "done"
    FAIL = "fail"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(slots=True)
class DeviceInfo:
    serial: str
    state: str
    model: str | None = None
    product: str | None = None
    device: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class UIElement:
    id: str
    text: str = ""
    role: str = "unknown"
    bbox: list[int] = field(default_factory=lambda: [0, 0, 0, 0])
    clickable: bool = False
    editable: bool = False
    scrollable: bool = False
    enabled: bool = True
    source: list[str] = field(default_factory=list)
    confidence: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class OCRText:
    text: str
    bbox: list[int]
    confidence: float = 0.0
    source: str = "ocr"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class UIState:
    screen_id: str
    app_package: str | None = None
    activity: str | None = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    screenshot_path: str | None = None
    elements: list[UIElement] = field(default_factory=list)
    page_semantics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["elements"] = [element.to_dict() for element in self.elements]
        return data


@dataclass(slots=True)
class AgentAction:
    action: ActionType
    target_id: str | None = None
    x: int | None = None
    y: int | None = None
    text: str | None = None
    reason: str = ""
    risk_level: RiskLevel = RiskLevel.LOW
    direction: Literal["up", "down", "left", "right"] | None = None
    duration_ms: int = 300

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentAction":
        return cls(
            action=ActionType(data["action"]),
            target_id=data.get("target_id"),
            x=data.get("x"),
            y=data.get("y"),
            text=data.get("text"),
            reason=data.get("reason", ""),
            risk_level=RiskLevel(data.get("risk_level", RiskLevel.LOW.value)),
            direction=data.get("direction"),
            duration_ms=int(data.get("duration_ms", 300)),
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["action"] = self.action.value
        data["risk_level"] = self.risk_level.value
        return data


@dataclass(slots=True)
class ExecutionResult:
    success: bool
    action: AgentAction
    status: str
    message: str = ""
    executed: bool = False
    risk_assessment: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["action"] = self.action.to_dict()
        return data


@dataclass(slots=True)
class StateDiffResult:
    before_screen_id: str
    after_screen_id: str
    activity_changed: bool
    screen_changed: bool
    element_count_delta: int
    added_texts: list[str] = field(default_factory=list)
    removed_texts: list[str] = field(default_factory=list)
    popup_before: bool = False
    popup_after: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class VerificationResult:
    status: str
    success: bool
    reason: str
    diff: StateDiffResult | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["diff"] = self.diff.to_dict() if self.diff else None
        return data


@dataclass(slots=True)
class ReflectionResult:
    error_type: str
    recovery_action: AgentAction | None = None
    reason: str = ""
    should_retry: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["recovery_action"] = self.recovery_action.to_dict() if self.recovery_action else None
        return data
