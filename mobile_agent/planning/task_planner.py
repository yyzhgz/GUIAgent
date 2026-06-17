"""Simple rule-based task planner."""

from __future__ import annotations

import re

from mobile_agent.core.schema import ActionType, AgentAction, RiskLevel, UIElement, UIState
from mobile_agent.grounding.rule_grounder import RuleGrounder


class RuleBasedPlanner:
    def __init__(self, grounder: RuleGrounder | None = None, app_memory: dict | None = None) -> None:
        self.grounder = grounder or RuleGrounder(app_memory=app_memory)

    def plan(self, task: str, ui_state: UIState) -> list[AgentAction]:
        normalized = task.strip()
        actions: list[AgentAction] = []

        if self._wants_back(normalized):
            actions.append(AgentAction(action=ActionType.BACK, reason="Task asks to go back."))
            actions.append(AgentAction(action=ActionType.DONE, reason="Back navigation planned."))
            return actions

        search_text = self._extract_input_text(normalized)
        if search_text is not None or self._mentions_search(normalized):
            app_icon = self._find_app_launch_candidate(normalized, ui_state)
            if app_icon is not None:
                return [
                    AgentAction(
                        action=ActionType.CLICK,
                        target_id=app_icon.id,
                        reason=f"Open app from launcher using icon {app_icon.id}.",
                    )
                ]
            search_box = self.grounder.find_search_box(ui_state)
            first_content = self._find_first_content_candidate(ui_state) if self._requires_open_first_result(normalized) else None
            if search_box is not None:
                actions.append(
                    AgentAction(
                        action=ActionType.CLICK,
                        target_id=search_box.id,
                        reason=f"Focus search box {search_box.id}.",
                    )
                )
                if search_text:
                    actions.append(
                        AgentAction(
                            action=ActionType.INPUT,
                            target_id=search_box.id,
                            text=search_text,
                            reason=f"Input query: {search_text}",
                        )
                    )
            elif first_content is None:
                return [
                    AgentAction(
                        action=ActionType.FAIL,
                        reason="No search box found in current UIState.",
                        risk_level=RiskLevel.LOW,
                    )
                ]

            if self._requires_open_first_result(normalized):
                first = first_content or self._find_first_content_candidate(ui_state)
                if first:
                    actions.append(
                        AgentAction(
                            action=ActionType.CLICK,
                            target_id=first.id,
                            reason=f"Open first content item {first.id}.",
                        )
                    )
                else:
                    actions.append(
                        AgentAction(
                            action=ActionType.WAIT,
                            duration_ms=300,
                            reason="Wait for search results before opening the first item.",
                        )
                    )
            elif self._wants_submit(normalized):
                submit = self.grounder.find_submit_control(ui_state)
                if submit:
                    actions.append(
                        AgentAction(
                            action=ActionType.CLICK,
                            target_id=submit.id,
                            reason=f"Submit search with control {submit.id}.",
                        )
                    )
                else:
                    actions.append(
                        AgentAction(
                            action=ActionType.WAIT,
                            duration_ms=300,
                            reason="No submit control found; wait after input.",
                        )
                    )

            actions.append(AgentAction(action=ActionType.DONE, reason="Rule-based task finished."))
            return actions

        return [
            AgentAction(
                action=ActionType.FAIL,
                reason="RuleBasedPlanner only supports search/input/back tasks.",
            )
        ]

    def _extract_input_text(self, task: str) -> str | None:
        patterns = [
            r"(?:输入|type)\s*[\"“]?([^，,。；;]+?)[\"”]?$",
            r"search\s+for\s+[\"“]?(.+?)[\"”]?$",
            r"(?:搜索|搜一下|搜|查找|查询)\s*[\"“]?([^，,。；;]+?)(?:[\"”]?(?:，|,|。|；|;|$))",
        ]
        for pattern in patterns:
            match = re.search(pattern, task, re.IGNORECASE)
            if match:
                return self._clean_query(match.group(1))
        return None

    def _clean_query(self, text: str) -> str:
        text = text.strip(" \t\r\n。.!！?？\"'“”")
        for prefix in ("并", "然后", "一个"):
            text = text.removeprefix(prefix)
        return text.strip()

    def _mentions_search(self, task: str) -> bool:
        lowered = task.lower()
        return "搜索" in task or "搜" in task or "查找" in task or "查询" in task or "search" in lowered

    def _wants_submit(self, task: str) -> bool:
        lowered = task.lower()
        return any(keyword in lowered for keyword in ("提交", "搜索结果", "submit", "enter", "go"))

    def _wants_back(self, task: str) -> bool:
        lowered = task.lower()
        return "返回" in task or "back" in lowered

    def _requires_open_first_result(self, task: str) -> bool:
        lowered = task.lower()
        return (
            any(word in lowered for word in ("点开", "打开", "点击", "进入", "open", "click", "tap"))
            and any(word in lowered for word in ("第一个", "第一条", "第一项", "首个", "第1个", "第1条", "first"))
            and any(word in lowered for word in ("内容", "结果", "视频", "帖子", "直播", "item", "result", "content", "video"))
        )

    def _find_first_content_candidate(self, ui_state: UIState) -> UIElement | None:
        clickable = [element for element in ui_state.elements if element.enabled and element.clickable]
        for element in sorted(clickable, key=lambda item: (item.bbox[1], item.bbox[0])):
            text = element.text.lower()
            if any(keyword in text for keyword in ("carditem", "卡片", "内容", "视频", "鍗＄墖", "鍐呭", "瑙嗛")):
                return element
        for element in sorted(clickable, key=lambda item: (item.bbox[1], item.bbox[0])):
            left, top, right, bottom = element.bbox
            if top >= 250 and right - left >= 300 and bottom - top >= 30:
                return element
        return None

    def _find_app_launch_candidate(self, task: str, ui_state: UIState) -> UIElement | None:
        if not self._wants_open_app(task):
            return None
        if not self._looks_like_launcher(ui_state):
            return None
        candidates = [
            element
            for element in ui_state.elements
            if element.enabled and element.clickable and element.text and element.role in {"text_button", "button", "clickable"}
        ]
        scored = []
        for element in candidates:
            score = self._text_overlap_score(task, element.text)
            if score >= 2:
                scored.append((score, element))
        if not scored:
            return None
        return sorted(scored, key=lambda item: (-item[0], item[1].bbox[1], item[1].bbox[0]))[0][1]

    def _looks_like_launcher(self, ui_state: UIState) -> bool:
        if ui_state.app_package and "launcher" in ui_state.app_package.lower():
            return True
        return any(element.text == "主屏幕" for element in ui_state.elements)

    def _wants_open_app(self, task: str) -> bool:
        lowered = task.lower()
        return any(word in lowered for word in ("app", "应用", "打开", "启动", "鎵撳紑", "鍚姩"))

    def _text_overlap_score(self, task: str, text: str) -> int:
        ignored = set(" \t\r\napp应用打开启动搜索点击并第一个内容，。,.!?鎵撳紑鎼滅储鐐瑰嚮骞剁涓€涓唴瀹")
        task_chars = {char for char in task.lower() if char not in ignored}
        text_chars = {char for char in text.lower() if char not in ignored}
        return len(task_chars & text_chars)
