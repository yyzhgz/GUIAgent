"""Verify whether an executed action changed UI state as expected."""

from __future__ import annotations

from mobile_agent.core.schema import ActionType, AgentAction, ExecutionResult, UIState, VerificationResult
from mobile_agent.verification.state_diff import StateDiff


class Verifier:
    def __init__(self, state_diff: StateDiff | None = None) -> None:
        self.state_diff = state_diff or StateDiff()

    def verify(
        self,
        before: UIState,
        after: UIState | None,
        action: AgentAction,
        execution: ExecutionResult | dict,
    ) -> VerificationResult:
        execution_success = execution.success if isinstance(execution, ExecutionResult) else bool(execution.get("success"))
        if action.action in {ActionType.DONE, ActionType.FAIL}:
            return VerificationResult(
                status=action.action.value,
                success=execution_success,
                reason="Terminal action does not require state transition.",
            )

        if not execution_success:
            status = execution.status if isinstance(execution, ExecutionResult) else str(execution.get("status", "execution_failed"))
            reason = execution.message if isinstance(execution, ExecutionResult) else str(execution.get("message") or "Action executor reported failure.")
            return VerificationResult(
                status=status or "execution_failed",
                success=False,
                reason=reason,
            )

        if after is None:
            return VerificationResult(
                status="missing_after_state",
                success=False,
                reason="No after-state was collected for verification.",
            )

        diff = self.state_diff.compare(before, after)

        if diff.popup_after and not diff.popup_before:
            return VerificationResult(
                status="popup_blocked",
                success=False,
                reason="A popup appeared after the action and may block progress.",
                diff=diff,
            )

        if self._has_no_results(after):
            return VerificationResult(
                status="no_results",
                success=False,
                reason="The page says there are no matching results to act on.",
                diff=diff,
            )

        if action.action == ActionType.INPUT and action.text:
            if self._text_appears(after, action.text):
                return VerificationResult(
                    status="input_success",
                    success=True,
                    reason="Input text appears in the after-state.",
                    diff=diff,
                )
            if not self.state_diff.is_no_change(diff):
                return VerificationResult(
                    status="changed",
                    success=True,
                    reason="State changed after input, but exact text was not visible in UIState.",
                    diff=diff,
                )

        if diff.activity_changed or diff.screen_changed:
            return VerificationResult(
                status="page_transition",
                success=True,
                reason="Activity or screen signature changed after action.",
                diff=diff,
            )

        if self.state_diff.is_no_change(diff):
            return VerificationResult(
                status="no_change",
                success=False,
                reason="No meaningful UI state change was detected.",
                diff=diff,
            )

        return VerificationResult(
            status="changed",
            success=True,
            reason="UI state changed after action.",
            diff=diff,
        )

    def _text_appears(self, state: UIState, text: str) -> bool:
        needle = "".join(text.lower().split())
        return any(needle in "".join(element.text.lower().split()) for element in state.elements if element.text)

    def _has_no_results(self, state: UIState) -> bool:
        text = " ".join(element.text.lower() for element in state.elements if element.text)
        keywords = (
            "没有搜到",
            "没有搜索到",
            "没有找到",
            "无搜索结果",
            "无结果",
            "未找到",
            "no results",
            "no matching",
            "not found",
            "娌℃湁鎼滃埌",
            "娌℃湁鎼滅储鍒",
            "娌℃湁鎵惧埌",
        )
        return any(keyword.lower() in text for keyword in keywords)
