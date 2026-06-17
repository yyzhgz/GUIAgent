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
        seen_screen_ids: set[str] | None = None,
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

        if diff.popup_after and not diff.popup_before and self._is_blocking_popup(after):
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
            if self._looks_like_search_text(action.text) or action.reason.lower().find("search") >= 0 or "\u641c\u7d22" in action.reason:
                return VerificationResult(
                    status="input_text_missing",
                    success=False,
                    reason="Input was sent, but the requested search text is not visible in the after-state.",
                    diff=diff,
                )
            if not self.state_diff.is_no_change(diff):
                return VerificationResult(
                    status="changed",
                    success=True,
                    reason="State changed after input, but exact text was not visible in UIState.",
                    diff=diff,
                )

        if action.action == ActionType.SUBMIT:
            if self._still_on_search_suggestion_page(after, before):
                return VerificationResult(
                    status="search_not_submitted",
                    success=False,
                    reason="Submit was sent, but the UI still shows the search input with history/suggestion context.",
                    diff=diff,
                )

        if diff.activity_changed:
            return VerificationResult(
                status="page_transition",
                success=True,
                reason="Activity changed after action.",
                diff=diff,
            )

        if diff.screen_changed:
            if seen_screen_ids and after.screen_id in seen_screen_ids:
                return VerificationResult(
                    status="revisited_screen",
                    success=True,
                    reason=(
                        "Screen signature changed, but this exact screen was already observed earlier in "
                        "this run; the action likely did not make new progress (e.g. a flickering/auto-"
                        "refreshing surface rather than real navigation)."
                    ),
                    diff=diff,
                )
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

    def _looks_like_search_text(self, text: str) -> bool:
        return bool(text and any("\u4e00" <= char <= "\u9fff" for char in text))

    def _still_on_search_suggestion_page(self, after: UIState, before: UIState) -> bool:
        query = self._visible_input_text(after) or self._visible_input_text(before)
        if not query:
            return False
        texts = " ".join(element.text.lower() for element in after.elements if element.text)
        has_search_input = any(element.role == "input_box" and query in element.text for element in after.elements)
        if has_search_input and self._looks_like_keyboard_search_surface(after):
            return True
        suggestion_words = (
            "\u5386\u53f2\u641c\u7d22",
            "\u731c\u4f60\u60f3\u641c",
            "\u5927\u5bb6\u90fd\u5728\u770b",
            "\u70ed\u641c",
            "\u5386\u53f2\u641c\u7d22",
            "\u731c\u4f60\u60f3\u641c",
            "\u5927\u5bb6\u90fd\u5728\u770b",
            "\u70ed\u641c",
            "history",
            "suggest",
        )
        return has_search_input and any(word in texts for word in suggestion_words)

    def _looks_like_keyboard_search_surface(self, state: UIState) -> bool:
        has_search_button = any(
            element.enabled
            and element.clickable
            and not element.editable
            and element.role in {"button", "text_button"}
            and any(word in element.text.lower() for word in ("\u641c\u7d22", "search"))
            for element in state.elements
        )
        if not has_search_button:
            return False

        _, screen_height = self._screen_size(state)
        bottom_labels = {
            element.text.strip().lower()
            for element in state.elements
            if element.text and element.bbox[1] >= screen_height * 0.85
        }
        ime_words = {"clear", "text", "switch", "ime", "\u5207\u6362\u8f93\u5165\u6cd5"}
        return bool(bottom_labels & ime_words)

    def _visible_input_text(self, state: UIState) -> str | None:
        for element in state.elements:
            if element.role == "input_box" and element.text and not self._looks_like_placeholder(element.text):
                return element.text
        return None

    def _screen_size(self, state: UIState) -> tuple[int, int]:
        if not state.elements:
            return (1200, 1920)
        width = max(max(element.bbox[0], element.bbox[2]) for element in state.elements) or 1200
        height = max(max(element.bbox[1], element.bbox[3]) for element in state.elements) or 1920
        return width, height

    def _looks_like_placeholder(self, text: str) -> bool:
        lowered = text.lower()
        compact = "".join(lowered.split())
        if any(separator in compact for separator in (",", "\uff0c", ":", "\uff1a")):
            return False
        placeholders = ("搜索", "search", "请输入", "主播", "直播", "游戏")
        return any(compact == "".join(word.lower().split()) for word in placeholders)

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
        )
        return any(keyword.lower() in text for keyword in keywords)

    def _is_blocking_popup(self, state: UIState) -> bool:
        semantics = state.page_semantics
        if semantics.get("dismiss_target_id"):
            return True
        popup_type = semantics.get("popup_type")
        return popup_type in {"login_required", "permission"}
