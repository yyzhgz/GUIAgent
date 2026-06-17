"""Execute validated actions through the device controller."""

from __future__ import annotations

import time

from mobile_agent.core.exceptions import ADBError
from mobile_agent.core.schema import ActionType, AgentAction, ExecutionResult, UIState
from mobile_agent.device.adb_controller import ADBController
from mobile_agent.execution.action_validator import ActionValidator, ResolvedAction
from mobile_agent.safety.safety_policy import SafetyPolicy


class ActionExecutor:
    def __init__(
        self,
        adb: ADBController,
        validator: ActionValidator | None = None,
        safety_policy: SafetyPolicy | None = None,
    ) -> None:
        self.adb = adb
        self.validator = validator or ActionValidator()
        self.safety_policy = safety_policy or SafetyPolicy()

    def execute(
        self,
        action: AgentAction | dict,
        ui_state: UIState | None = None,
        override_safety: bool = False,
    ) -> ExecutionResult:
        resolved = self._resolve(action, ui_state)
        protocol_action = resolved.action
        safety = self.safety_policy.check(protocol_action, ui_state=ui_state, target=resolved.target)
        if safety.blocked and not override_safety:
            return ExecutionResult(
                False,
                protocol_action,
                "safety_blocked",
                safety.reason,
                executed=False,
                risk_assessment=safety.to_dict(),
            )
        risk_assessment = safety.to_dict() if safety.blocked else None

        if protocol_action.action == ActionType.CLICK:
            try:
                self.adb.tap(int(resolved.x), int(resolved.y))
            except ADBError as exc:
                return self._failed(protocol_action, str(exc), risk_assessment)
            return self._ok(protocol_action, f"clicked at ({resolved.x}, {resolved.y})", risk_assessment)

        if protocol_action.action == ActionType.INPUT:
            try:
                if resolved.x is not None and resolved.y is not None:
                    self.adb.tap(int(resolved.x), int(resolved.y))
                method = self.adb.input_text(protocol_action.text or "")
            except ADBError as exc:
                return self._failed(protocol_action, str(exc), risk_assessment)
            message = f"input text sent via {method}" if method else "input text sent"
            return self._ok(protocol_action, message, risk_assessment)

        if protocol_action.action == ActionType.SUBMIT:
            try:
                if resolved.x is not None and resolved.y is not None:
                    self.adb.tap(int(resolved.x), int(resolved.y))
                method = self.adb.press_search()
            except ADBError as exc:
                return self._failed(protocol_action, str(exc), risk_assessment)
            return self._ok(protocol_action, f"submit sent via {method}", risk_assessment)

        if protocol_action.action == ActionType.SWIPE:
            x1, y1, x2, y2 = self._swipe_points(protocol_action.direction or "up")
            try:
                self.adb.swipe(x1, y1, x2, y2, protocol_action.duration_ms)
            except ADBError as exc:
                return self._failed(protocol_action, str(exc), risk_assessment)
            return self._ok(protocol_action, f"swiped {protocol_action.direction}", risk_assessment)

        if protocol_action.action == ActionType.BACK:
            try:
                self.adb.back()
            except ADBError as exc:
                return self._failed(protocol_action, str(exc), risk_assessment)
            return self._ok(protocol_action, "back key sent", risk_assessment)

        if protocol_action.action == ActionType.HOME:
            try:
                self.adb.home()
            except ADBError as exc:
                return self._failed(protocol_action, str(exc), risk_assessment)
            return self._ok(protocol_action, "home key sent", risk_assessment)

        if protocol_action.action == ActionType.WAIT:
            time.sleep(max(0, protocol_action.duration_ms) / 1000)
            return self._ok(protocol_action, f"waited {protocol_action.duration_ms}ms", risk_assessment)

        if protocol_action.action == ActionType.DONE:
            return ExecutionResult(True, protocol_action, "done", "task marked done", executed=False)

        if protocol_action.action == ActionType.FAIL:
            return ExecutionResult(False, protocol_action, "fail", protocol_action.reason, executed=False)

        return ExecutionResult(False, protocol_action, "unsupported", "unsupported action", executed=False)

    def _resolve(self, action: AgentAction | dict, ui_state: UIState | None) -> ResolvedAction:
        if isinstance(action, dict):
            return self.validator.parse_and_validate(action, ui_state)
        return self.validator.validate(action, ui_state)

    def _swipe_points(self, direction: str) -> tuple[int, int, int, int]:
        points = {
            "up": (540, 1500, 540, 500),
            "down": (540, 500, 540, 1500),
            "left": (900, 1000, 180, 1000),
            "right": (180, 1000, 900, 1000),
        }
        return points[direction]

    def _ok(self, action: AgentAction, message: str, risk_assessment: dict | None = None) -> ExecutionResult:
        return ExecutionResult(True, action, "executed", message, executed=True, risk_assessment=risk_assessment)

    def _failed(self, action: AgentAction, message: str, risk_assessment: dict | None = None) -> ExecutionResult:
        return ExecutionResult(False, action, "execution_failed", message, executed=False, risk_assessment=risk_assessment)
