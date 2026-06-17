"""Recovery policy for common GUI-agent failures."""

from __future__ import annotations

from mobile_agent.core.schema import ActionType, AgentAction, ReflectionResult, UIState, VerificationResult
from mobile_agent.reflection.error_detector import ErrorDetector


class RecoveryPolicy:
    def __init__(self, detector: ErrorDetector | None = None) -> None:
        self.detector = detector or ErrorDetector()

    def reflect(
        self,
        verification: VerificationResult | dict,
        failed_action: AgentAction,
        before_state: UIState | None = None,
        after_state: UIState | None = None,
    ) -> ReflectionResult:
        error_type = self.detector.detect(verification)
        if error_type is None:
            return ReflectionResult(
                error_type="none",
                reason="No recoverable error detected.",
                should_retry=False,
            )

        if error_type == "no_change":
            return ReflectionResult(
                error_type=error_type,
                recovery_action=None,
                reason="The UI did not change; let the planner choose a different target next.",
                should_retry=False,
            )

        if error_type == "revisited_screen":
            return ReflectionResult(
                error_type=error_type,
                recovery_action=None,
                reason="The action landed back on an already-visited screen; let the planner choose a different target or approach next.",
                should_retry=False,
            )

        if error_type == "popup_blocked":
            close_action = self._popup_close_action(after_state) or AgentAction(
                action=ActionType.BACK,
                reason="Close blocking popup with Back.",
            )
            return ReflectionResult(
                error_type=error_type,
                recovery_action=close_action,
                reason="A popup appears to block the flow.",
                should_retry=True,
            )

        if error_type == "target_not_found":
            return ReflectionResult(
                error_type=error_type,
                recovery_action=AgentAction(
                    action=ActionType.SWIPE,
                    direction="up",
                    duration_ms=450,
                    reason="Swipe up to search for the missing target.",
                ),
                reason="The target was not found in the visible UI.",
                should_retry=True,
            )

        if error_type == "wrong_page":
            return ReflectionResult(
                error_type=error_type,
                recovery_action=AgentAction(
                    action=ActionType.BACK,
                    reason="Return from the wrong page.",
                ),
                reason="The agent appears to be on an unexpected page.",
                should_retry=True,
            )

        return ReflectionResult(
            error_type=error_type,
            recovery_action=None,
            reason="No safe recovery action is available for this error.",
            should_retry=False,
        )

    def _popup_close_action(self, state: UIState | None) -> AgentAction | None:
        if state is None:
            return None
        dismiss_target_id = state.page_semantics.get("dismiss_target_id")
        if isinstance(dismiss_target_id, str):
            for element in state.elements:
                if element.id == dismiss_target_id and element.enabled and element.clickable:
                    return AgentAction(
                        action=ActionType.CLICK,
                        target_id=element.id,
                        reason=f"Close popup using semantic dismiss target {element.id}.",
                    )
        keywords = ("关闭", "取消", "确定", "知道了", "稍后", "close", "cancel", "ok", "dismiss")
        for element in state.elements:
            if not element.enabled or not element.clickable:
                continue
            normalized = element.text.lower()
            if any(keyword.lower() in normalized for keyword in keywords):
                return AgentAction(
                    action=ActionType.CLICK,
                    target_id=element.id,
                    reason=f"Close popup using control {element.id}.",
                )
        return None

    def _clone_action(self, action: AgentAction, reason_prefix: str) -> AgentAction:
        return AgentAction(
            action=action.action,
            target_id=action.target_id,
            x=action.x,
            y=action.y,
            text=action.text,
            reason=f"{reason_prefix}{action.reason}",
            risk_level=action.risk_level,
            direction=action.direction,
            duration_ms=action.duration_ms,
        )
