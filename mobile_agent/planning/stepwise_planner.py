"""Stepwise planner with guards around model output."""

from __future__ import annotations

import re

from mobile_agent.core.schema import ActionType, AgentAction, UIElement, UIState
from mobile_agent.core.exceptions import ActionValidationError
from mobile_agent.execution.action_validator import ActionValidator
from mobile_agent.models.base import BaseLLMClient, ModelClientError
from mobile_agent.models.factory import build_llm_client
from mobile_agent.planning.task_planner import RuleBasedPlanner


class StepwiseLLMPlanner:
    def __init__(self, llm_client: BaseLLMClient | None = None, llm_config: dict | None = None) -> None:
        self.llm_client = llm_client or build_llm_client(llm_config)
        self.validator = ActionValidator()

    def next_action(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict],
        app_memory: dict | None = None,
    ) -> AgentAction:
        try:
            raw_action = self.llm_client.decide_next_action(task, ui_state, history=history, app_memory=app_memory)
            action = self.validator.parse(raw_action)
        except (ModelClientError, ActionValidationError, ValueError, KeyError):
            actions = RuleBasedPlanner(app_memory=app_memory).plan(task, ui_state)
            action = actions[min(len(history), max(0, len(actions) - 1))]

        action = self._guard_permission_popup(action, ui_state)
        action = self._guard_search_before_content(task, action, ui_state, history)
        action = self._guard_repeated_failed_action(task, action, ui_state, history)
        action = self._guard_search_query(task, action, history)
        action = self._guard_pending_search_submit(task, action, ui_state, history)
        action = self._guard_content_grounding(task, action, ui_state, history)
        return self._guard_done_requires_result_open(task, action, ui_state, history)

    def _guard_permission_popup(self, action: AgentAction, ui_state: UIState) -> AgentAction:
        if not ui_state.page_semantics.get("has_popup"):
            return action
        page_text = " ".join(element.text.lower() for element in ui_state.elements if element.text)
        if not any(keyword in page_text for keyword in self._permission_keywords()):
            return action

        safe_dismiss = self._find_popup_control(ui_state, self._deny_keywords())
        if safe_dismiss:
            return AgentAction(
                action=ActionType.CLICK,
                target_id=safe_dismiss.id,
                reason=f"Dismiss optional permission/sensitive popup with conservative control {safe_dismiss.id}.",
            )

        close = self._find_popup_control(ui_state, self._close_keywords())
        if close:
            return AgentAction(
                action=ActionType.CLICK,
                target_id=close.id,
                reason=f"Close permission/sensitive popup with control {close.id}.",
            )
        return action

    def _guard_search_before_content(
        self,
        task: str,
        action: AgentAction,
        ui_state: UIState,
        history: list[dict],
    ) -> AgentAction:
        if not self._requires_search_then_open_content(task):
            return action
        if self._has_successful_input(history):
            return action
        if action.action == ActionType.CLICK:
            target = self._find_element(ui_state, action.target_id)
            if target and self._is_search_entry_candidate(target, ui_state):
                return action
            search_entry = self._find_search_entry(ui_state)
            if search_entry:
                return AgentAction(
                    action=ActionType.CLICK,
                    target_id=search_entry.id,
                    reason=f"Task requires search before opening content; focus search entry {search_entry.id}.",
                )
        if action.action in {ActionType.DONE, ActionType.WAIT, ActionType.FAIL} and self._has_search_entry_attempt(history):
            query = self._extract_search_query(task)
            if query:
                return AgentAction(
                    action=ActionType.INPUT,
                    text=query,
                    reason=f"Search entry was already tapped; input query: {query}",
                )
        return action

    def _guard_repeated_failed_action(
        self,
        task: str,
        action: AgentAction,
        ui_state: UIState,
        history: list[dict],
    ) -> AgentAction:
        if not history:
            return action
        last = history[-1]
        last_action = last.get("action", {})
        last_status = last.get("verification", {}).get("status")
        same_action = last_action.get("action") == action.action.value
        same_target = last_action.get("target_id") == action.target_id
        same_text = (last_action.get("text") or "") == (action.text or "")
        is_repeating_failed_target = last_status == "no_change" and same_action and same_target and same_text
        target_is_known_bad = action.target_id and action.target_id in self._failed_click_targets(history)

        if (is_repeating_failed_target or target_is_known_bad) and self._requires_open_first_result(task):
            if self._is_search_pending(ui_state, history, task):
                search_box = self._find_search_input(ui_state, self._latest_input_text(history) or self._extract_search_query(task))
                if search_box:
                    return self._submit_search_action(search_box)
            candidate = self._find_first_content_candidate(ui_state, exclude_ids=self._failed_click_targets(history))
            if candidate:
                return AgentAction(
                    action=ActionType.CLICK,
                    target_id=candidate.id,
                    reason=f"Previous target did not change the UI; try alternate content candidate {candidate.id}.",
                )

        if is_repeating_failed_target:
            return AgentAction(
                action=ActionType.FAIL,
                reason="Planner repeated the same action after no_change; stop to avoid a loop.",
            )
        return action

    def _guard_search_query(self, task: str, action: AgentAction, history: list[dict]) -> AgentAction:
        query = self._extract_search_query(task)
        if not query:
            return action
        has_input = any(record.get("action", {}).get("action") == "input" for record in history)
        has_click = any(record.get("action", {}).get("action") == "click" for record in history)
        if has_click and not has_input and self._has_search_entry_attempt(history):
            return AgentAction(
                action=ActionType.INPUT,
                text=query,
                reason=f"Search entry was already tapped; input query: {query}",
            )
        if has_click and not has_input and action.action in {ActionType.DONE, ActionType.WAIT, ActionType.FAIL}:
            return AgentAction(
                action=ActionType.INPUT,
                text=query,
                reason=f"Continue search task by inputting query: {query}",
            )
        return action

    def _guard_pending_search_submit(
        self,
        task: str,
        action: AgentAction,
        ui_state: UIState,
        history: list[dict],
    ) -> AgentAction:
        if not self._is_search_pending(ui_state, history, task):
            return action
        search_box = self._find_search_input(ui_state, self._latest_input_text(history) or self._extract_search_query(task))
        return self._submit_search_action(search_box) if search_box else action

    def _guard_content_grounding(
        self,
        task: str,
        action: AgentAction,
        ui_state: UIState,
        history: list[dict],
    ) -> AgentAction:
        if action.action != ActionType.CLICK or not self._requires_open_first_result(task):
            return action
        if self._mentions_search(task) and not self._has_successful_input(history):
            search_entry = self._find_search_entry(ui_state)
            if search_entry:
                return AgentAction(
                    action=ActionType.CLICK,
                    target_id=search_entry.id,
                    reason=f"Do not open feed content before searching; focus search entry {search_entry.id}.",
                )
            return AgentAction(
                action=ActionType.FAIL,
                reason="Task requires search before opening the first content item, but no search entry was found.",
            )
        target = self._find_element(ui_state, action.target_id)
        if target and self._is_content_candidate(target):
            return action
        candidate = self._find_first_content_candidate(ui_state, exclude_ids=self._failed_click_targets(history))
        if candidate:
            return AgentAction(
                action=ActionType.CLICK,
                target_id=candidate.id,
                reason=f"Grounding guard replaced non-content target {action.target_id} with content candidate {candidate.id}.",
            )
        return action

    def _guard_done_requires_result_open(
        self,
        task: str,
        action: AgentAction,
        ui_state: UIState,
        history: list[dict],
    ) -> AgentAction:
        if action.action != ActionType.DONE or not self._requires_open_first_result(task):
            return action
        if self._done_goal_is_satisfied(task, ui_state, history):
            return action

        if self._is_search_pending(ui_state, history, task):
            search_box = self._find_search_input(ui_state, self._latest_input_text(history) or self._extract_search_query(task))
            if search_box:
                return self._submit_search_action(search_box)

        candidate = self._find_first_content_candidate(ui_state, exclude_ids=self._failed_click_targets(history))
        if candidate:
            return AgentAction(
                action=ActionType.CLICK,
                target_id=candidate.id,
                reason=f"Task still requires opening the actual content page; click candidate {candidate.id}.",
            )
        return AgentAction(
            action=ActionType.FAIL,
            reason="Task is not complete: the UI is not verified as the requested searched content, and no suitable next content candidate was found.",
        )

    def _done_goal_is_satisfied(self, task: str, ui_state: UIState, history: list[dict]) -> bool:
        if self._mentions_search(task):
            if not self._has_successful_input(history):
                return False
            if not self._has_content_click_after_latest_input(history):
                return False
        return self._looks_like_content_detail(ui_state)

    def _is_search_pending(self, ui_state: UIState, history: list[dict], task: str) -> bool:
        if not self._mentions_search(task):
            return False
        if not self._has_successful_input(history):
            return False
        if self._has_submit_after_latest_input(history):
            return False
        query = self._latest_input_text(history) or self._extract_search_query(task)
        return self._looks_like_search_pending(ui_state, query)

    def _submit_search_action(self, search_box: UIElement) -> AgentAction:
        return AgentAction(
            action=ActionType.SUBMIT,
            target_id=search_box.id,
            reason=f"Search query is typed but not submitted; focus {search_box.id} and send Enter/Search.",
        )

    def _requires_open_first_result(self, task: str) -> bool:
        lowered = task.lower()
        open_words = (
            "\u6253\u5f00",
            "\u70b9\u5f00",
            "\u70b9\u51fb",
            "\u8fdb\u5165",
            "open",
            "click",
            "tap",
            "鎵撳紑",
            "鐐瑰紑",
            "鐐瑰嚮",
            "杩涘叆",
        )
        first_words = (
            "\u7b2c\u4e00\u4e2a",
            "\u7b2c\u4e00\u6761",
            "\u7b2c\u4e00\u9879",
            "\u9996\u4e2a",
            "first",
            "绗竴涓",
            "绗竴鏉",
            "绗竴椤",
            "棣栦釜",
        )
        result_words = (
            "\u5185\u5bb9",
            "\u7ed3\u679c",
            "\u89c6\u9891",
            "\u76f4\u64ad",
            "\u5e16\u5b50",
            "item",
            "result",
            "content",
            "video",
            "鍐呭",
            "缁撴灉",
            "瑙嗛",
            "鐩存挱",
            "甯栧瓙",
        )
        return (
            any(word in lowered for word in open_words)
            and any(word in lowered for word in first_words)
            and any(word in lowered for word in result_words)
        )

    def _requires_search_then_open_content(self, task: str) -> bool:
        return self._mentions_search(task) and self._requires_open_first_result(task)

    def _looks_like_content_detail(self, ui_state: UIState) -> bool:
        if ui_state.page_semantics.get("page_type") == "content_detail":
            return True
        roles = {element.role for element in ui_state.elements}
        texts = " ".join(element.text.lower() for element in ui_state.elements if element.text)
        has_search_input = "input_box" in roles and any(word in texts for word in self._search_context_keywords())
        has_media_controls = any(word in texts for word in self._interaction_keywords())
        has_card_list_markers = any(word in texts for word in self._content_keywords() + self._search_context_keywords())
        return has_media_controls and not has_search_input and not has_card_list_markers

    def _find_first_content_candidate(self, ui_state: UIState, exclude_ids: set[str] | None = None) -> UIElement | None:
        exclude_ids = exclude_ids or set()
        clickable = [
            element
            for element in ui_state.elements
            if element.enabled and element.clickable and element.id not in exclude_ids
        ]
        preferred = []
        fallback = []
        for element in clickable:
            left, top, right, bottom = element.bbox
            width = right - left
            height = bottom - top
            text = element.text.lower()
            if self._is_non_content_control(element):
                continue
            if any(keyword in text for keyword in self._content_keywords()):
                preferred.append(element)
                continue
            if top >= 300 and width >= 500 and height >= 180:
                fallback.append(element)

        candidates = preferred or fallback
        return self._sort_content_candidates(candidates)[0] if candidates else None

    def _is_non_content_control(self, element: UIElement) -> bool:
        text = element.text.lower()
        left, top, right, bottom = element.bbox
        if top < 120:
            return True
        return any(keyword in text for keyword in self._non_content_keywords())

    def _is_content_candidate(self, element: UIElement) -> bool:
        if not element.enabled or not element.clickable:
            return False
        if self._is_non_content_control(element):
            return False
        left, top, right, bottom = element.bbox
        width = right - left
        height = bottom - top
        text = element.text.lower()
        return any(keyword in text for keyword in self._content_keywords()) or (top >= 300 and width >= 500 and height >= 180)

    def _find_search_entry(self, ui_state: UIState) -> UIElement | None:
        explicit = self._find_search_input(ui_state, self._extract_visible_query(ui_state))
        if explicit:
            return explicit
        candidates = [
            element
            for element in ui_state.elements
            if element.enabled and element.clickable and self._is_search_entry_candidate(element, ui_state)
        ]
        return sorted(candidates, key=lambda item: (item.bbox[1], item.bbox[0]))[0] if candidates else None

    def _is_search_entry_candidate(self, element: UIElement, ui_state: UIState) -> bool:
        if not element.enabled or not element.clickable:
            return False
        text = element.text.lower()
        if element.editable or element.role == "input_box" or any(keyword in text for keyword in self._search_context_keywords()):
            return True

        left, top, right, bottom = element.bbox
        width = right - left
        height = bottom - top
        if top <= 140 and width >= 300 and 30 <= height <= 100:
            page_text = " ".join(item.text.lower() for item in ui_state.elements if item.text)
            has_home_feed = any(word in page_text for word in ("首页", "推荐", "热门", "home", "recommend"))
            return has_home_feed
        return False

    def _content_keywords(self) -> tuple[str, ...]:
        return (
            "carditem",
            "carditem-",
            "\u5361\u7247",
            "\u5185\u5bb9",
            "\u89c6\u9891",
            "\u76f4\u64ad",
            "鍗＄墖",
            "鍐呭",
            "瑙嗛",
            "鐩存挱",
            "閸楋紕澧",
            "閸愬懎顔",
            "鐟欏棝顣",
        )

    def _interaction_keywords(self) -> tuple[str, ...]:
        return (
            "\u8bc4\u8bba",
            "\u5206\u4eab",
            "\u70b9\u8d5e",
            "\u5173\u6ce8",
            "comment",
            "share",
            "鍏虫敞",
            "璇勮",
            "鍒嗕韩",
            "鐐硅禐",
        )

    def _search_context_keywords(self) -> tuple[str, ...]:
        return (
            "\u641c\u7d22",
            "\u5386\u53f2\u641c\u7d22",
            "\u731c\u4f60\u60f3\u641c",
            "search",
            "history",
            "鎼滅储",
            "鍘嗗彶鎼滅储",
            "鐚滀綘鎯虫悳",
        )

    def _non_content_keywords(self) -> tuple[str, ...]:
        return (
            "\u641c\u7d22",
            "\u5386\u53f2",
            "\u731c\u4f60",
            "\u66f4\u591a",
            "\u5173\u6ce8",
            "\u8bc4\u8bba",
            "\u5206\u4eab",
            "\u70b9\u8d5e",
            "\u8fd4\u56de",
            "\u6e05\u9664",
            "search",
            "history",
            "more",
            "follow",
            "comment",
            "share",
            "鎼滅储",
            "鍘嗗彶",
            "鐚滀綘",
            "鏇村",
            "鍏虫敞",
            "璇勮",
            "鍒嗕韩",
            "鐐硅禐",
            "杩斿洖",
            "娓呴櫎",
        )

    def _sort_content_candidates(self, elements: list[UIElement]) -> list[UIElement]:
        def score(element: UIElement) -> tuple[int, int, int]:
            left, top, right, bottom = element.bbox
            height = bottom - top
            text = element.text.lower()
            keyword_priority = 0 if any(keyword in text for keyword in self._content_keywords()) else 1
            return (keyword_priority, max(0, top - 350), -height)

        return sorted(elements, key=score)

    def _failed_click_targets(self, history: list[dict]) -> set[str]:
        failed = set()
        for record in history:
            if record.get("action", {}).get("action") != "click":
                continue
            if record.get("verification", {}).get("status") == "no_change":
                target_id = record.get("action", {}).get("target_id")
                if target_id:
                    failed.add(target_id)
        return failed

    def _has_search_entry_attempt(self, history: list[dict]) -> bool:
        for record in history:
            action = record.get("action", {})
            if action.get("action") != "click":
                continue
            reason = (action.get("reason") or "").lower()
            message = record.get("result", {}).get("message", "")
            no_change = record.get("verification", {}).get("status") == "no_change"
            if "search" in reason or "\u641c\u7d22" in reason or "\u9398\u6edd\u50a8" in reason:
                return True
            if no_change and any(point in message for point in ("(477, 80)", "(918, 80)")):
                return True
        return False

    def _mentions_search(self, task: str) -> bool:
        lowered = task.lower()
        return any(
            word in lowered
            for word in (
                "\u641c\u7d22",
                "\u641c",
                "\u67e5\u627e",
                "\u67e5\u8be2",
                "search",
                "鎼滅储",
                "鎼",
                "鏌ユ壘",
                "鏌ヨ",
            )
        )

    def _has_successful_input(self, history: list[dict]) -> bool:
        return any(
            record.get("action", {}).get("action") == "input"
            and record.get("verification", {}).get("success")
            for record in history
        )

    def _latest_input_text(self, history: list[dict]) -> str | None:
        for record in reversed(history):
            action = record.get("action", {})
            if action.get("action") == "input" and action.get("text"):
                return str(action.get("text"))
        return None

    def _has_submit_after_latest_input(self, history: list[dict]) -> bool:
        latest_input_index = None
        for index, record in enumerate(history):
            if record.get("action", {}).get("action") == "input":
                latest_input_index = index
        if latest_input_index is None:
            return False
        for record in history[latest_input_index + 1 :]:
            if record.get("action", {}).get("action") == "submit" and record.get("result", {}).get("success"):
                return True
        return False

    def _has_content_click_after_latest_input(self, history: list[dict]) -> bool:
        latest_input_index = None
        for index, record in enumerate(history):
            if record.get("action", {}).get("action") == "input" and record.get("verification", {}).get("success"):
                latest_input_index = index
        if latest_input_index is None:
            return False
        for record in history[latest_input_index + 1 :]:
            action = record.get("action", {})
            if action.get("action") != "click":
                continue
            reason = (action.get("reason") or "").lower()
            if any(keyword in reason for keyword in self._content_keywords()) or "content" in reason or "result" in reason:
                return True
        return False

    def _find_search_input(self, ui_state: UIState, query: str | None = None) -> UIElement | None:
        inputs = [
            element
            for element in ui_state.elements
            if element.enabled and element.clickable and (element.editable or element.role == "input_box")
        ]
        if query:
            compact_query = self._compact(query)
            for element in inputs:
                if compact_query and compact_query in self._compact(element.text):
                    return element
        return inputs[0] if inputs else None

    def _extract_visible_query(self, ui_state: UIState) -> str | None:
        for element in ui_state.elements:
            if element.role == "input_box" and element.text:
                return element.text
        return None

    def _looks_like_search_pending(self, ui_state: UIState, query: str | None = None) -> bool:
        texts = " ".join(element.text.lower() for element in ui_state.elements if element.text)
        has_query_input = self._find_search_input(ui_state, query) is not None
        has_search_context = any(keyword in texts for keyword in self._search_context_keywords())
        return has_query_input and has_search_context

    def _find_element(self, ui_state: UIState, target_id: str | None) -> UIElement | None:
        if not target_id:
            return None
        for element in ui_state.elements:
            if element.id == target_id:
                return element
        return None

    def _find_popup_control(self, ui_state: UIState, keywords: tuple[str, ...]) -> UIElement | None:
        for element in ui_state.elements:
            if not element.enabled or not element.clickable:
                continue
            text = element.text.lower()
            if any(keyword in text for keyword in keywords):
                return element
        return None

    def _permission_keywords(self) -> tuple[str, ...]:
        return (
            "\u6743\u9650",
            "\u6388\u6743",
            "\u8bbf\u95ee",
            "\u5141\u8bb8",
            "\u8bbe\u5907\u65e5\u5fd7",
            "permission",
            "authorize",
            "access",
            "allow",
            "鏉冮檺",
            "鎺堟潈",
            "璁块棶",
            "鍏佽",
            "璁惧鏃ュ織",
        )

    def _deny_keywords(self) -> tuple[str, ...]:
        return (
            "\u4e0d\u5141\u8bb8",
            "\u62d2\u7edd",
            "\u53d6\u6d88",
            "\u6682\u4e0d",
            "deny",
            "don't allow",
            "not allow",
            "cancel",
            "涓嶅厑璁",
            "鎷掔粷",
            "鍙栨秷",
            "绋嶅悗",
        )

    def _close_keywords(self) -> tuple[str, ...]:
        return (
            "\u5173\u95ed",
            "\u77e5\u9053\u4e86",
            "close",
            "dismiss",
            "ok",
            "鍏抽棴",
            "鐭ラ亾浜",
        )

    def _extract_search_query(self, task: str) -> str | None:
        quoted = re.search(r"[\"'“”‘’]([^\"'“”‘’]+)[\"'“”‘’]", task)
        if quoted:
            return self._clean_query(quoted.group(1))

        for marker in ("\u8f93\u5165", "type", "杈撳叆"):
            query = self._substring_after_marker(task, marker)
            if query:
                return query

        for marker in ("\u641c\u7d22", "\u67e5\u627e", "\u67e5\u8be2", "search for", "search", "鎼滅储", "鏌ユ壘", "鏌ヨ"):
            query = self._substring_after_marker(task, marker)
            if query:
                return query
        return None

    def _substring_after_marker(self, task: str, marker: str) -> str | None:
        lowered = task.lower()
        marker_lower = marker.lower()
        index = lowered.find(marker_lower)
        if index < 0:
            return None
        candidate = task[index + len(marker) :]
        candidate = self._clean_query(candidate)
        return candidate or None

    def _clean_query(self, text: str) -> str:
        text = text.strip(" \t\r\n,.;:!?\uff0c\u3002\uff1b\uff1a\uff01\uff1f\"'“”‘’鈥溾€?")
        split_markers = (
            "\u5e76\u8f93\u5165",
            "\u8f93\u5165",
            "\u5e76\u70b9\u5f00",
            "\u5e76\u6253\u5f00",
            "\uff0c\u70b9\u5f00",
            "\uff0c\u6253\u5f00",
            "\uff0c\u70b9\u51fb",
            "\u70b9\u5f00\u7b2c\u4e00",
            "\u6253\u5f00\u7b2c\u4e00",
            "\u70b9\u51fb\u7b2c\u4e00",
            "\u7b2c\u4e00\u4e2a",
            "\u7b2c\u4e00\u6761",
            "\u9996\u4e2a",
            "\u5e76",
            "\u7136\u540e",
            "\u518d",
            " and ",
            " then ",
            " open ",
            " click ",
            "骞",
            "鐒跺悗",
        )
        for marker in split_markers:
            index = text.find(marker)
            if index >= 0:
                text = text[:index]
        return text.strip(" \t\r\n,.;:!?\uff0c\u3002\uff1b\uff1a\uff01\uff1f\"'“”‘’鈥溾€?")

    def _compact(self, text: str) -> str:
        return "".join(text.lower().split())
