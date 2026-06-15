"""Validate structured actions before execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mobile_agent.core.exceptions import ActionValidationError
from mobile_agent.core.schema import ActionType, AgentAction, UIElement, UIState


@dataclass(slots=True)
class ResolvedAction:
    action: AgentAction
    x: int | None = None
    y: int | None = None
    target: UIElement | None = None


class ActionValidator:
    def parse(self, data: dict[str, Any]) -> AgentAction:
        if "action" not in data:
            raise ActionValidationError("Action JSON must include an 'action' field.")
        try:
            return AgentAction.from_dict(data)
        except ValueError as exc:
            raise ActionValidationError(f"Unsupported action type: {data.get('action')}") from exc
        except KeyError as exc:
            raise ActionValidationError(f"Missing required action field: {exc}") from exc

    def validate(self, action: AgentAction, ui_state: UIState | None = None) -> ResolvedAction:
        target = self._find_target(action.target_id, ui_state)
        x = action.x
        y = action.y
        if target and (x is None or y is None):
            x, y = self._center(target.bbox)

        if action.action == ActionType.CLICK:
            self._require_point(x, y, "click")
        elif action.action == ActionType.INPUT:
            if not action.text:
                raise ActionValidationError("input action requires non-empty text.")
            if action.target_id or x is not None or y is not None:
                self._require_point(x, y, "input target focus")
        elif action.action == ActionType.SUBMIT:
            if action.target_id or x is not None or y is not None:
                self._require_point(x, y, "submit target focus")
        elif action.action == ActionType.SWIPE:
            self._validate_swipe(action)
        elif action.action in {ActionType.BACK, ActionType.HOME, ActionType.WAIT, ActionType.DONE, ActionType.FAIL}:
            pass
        else:
            raise ActionValidationError(f"Unsupported action: {action.action.value}")

        return ResolvedAction(action=action, x=x, y=y, target=target)

    def parse_and_validate(self, data: dict[str, Any], ui_state: UIState | None = None) -> ResolvedAction:
        return self.validate(self.parse(data), ui_state)

    def _find_target(self, target_id: str | None, ui_state: UIState | None) -> UIElement | None:
        if not target_id:
            return None
        if ui_state is None:
            raise ActionValidationError("target_id requires a UIState for resolution.")
        for element in ui_state.elements:
            if element.id == target_id:
                return element
        raise ActionValidationError(f"target_id not found in UIState: {target_id}")

    def _center(self, bbox: list[int]) -> tuple[int, int]:
        x1, y1, x2, y2 = bbox
        return (x1 + x2) // 2, (y1 + y2) // 2

    def _require_point(self, x: int | None, y: int | None, label: str) -> None:
        if x is None or y is None:
            raise ActionValidationError(f"{label} action requires x/y or a resolvable target_id.")

    def _validate_swipe(self, action: AgentAction) -> None:
        if action.direction in {"up", "down", "left", "right"}:
            return
        raise ActionValidationError("swipe action requires direction: up, down, left, or right.")
