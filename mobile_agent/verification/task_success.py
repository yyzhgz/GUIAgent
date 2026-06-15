"""Task-level success checks independent from model output."""

from __future__ import annotations

from mobile_agent.core.schema import AgentAction, UIElement, UIState


class TaskSuccessChecker:
    """Infer whether a high-level task is complete from state and history."""

    def is_complete(
        self,
        task: str,
        state: UIState,
        history: list[dict],
        last_action: AgentAction | None = None,
    ) -> tuple[bool, str]:
        if self._requires_open_first_content(task):
            return self._opened_first_content(task, state, history, last_action)
        return False, "No task-level success rule matched."

    def _opened_first_content(
        self,
        task: str,
        state: UIState,
        history: list[dict],
        last_action: AgentAction | None,
    ) -> tuple[bool, str]:
        if not self._has_successful_input(history):
            return False, "Search text has not been input successfully yet."
        if last_action is None or last_action.action.value != "click":
            return False, "Last action did not attempt to open content."
        if self._mentions_search(task) and not self._has_content_click_after_latest_input(history):
            return False, "No content/result click has happened after the latest successful search input."
        if not self._last_click_was_content_like(state, last_action, history):
            return False, "Last click is not confidently tied to a content item."
        if self._looks_like_content_detail(state):
            return True, "Current UI looks like an opened content/detail page."
        return False, "Current UI still looks like a search/results surface."

    def _has_successful_input(self, history: list[dict]) -> bool:
        for record in history:
            action = record.get("action", {})
            verification = record.get("verification", {})
            if action.get("action") == "input" and verification.get("success"):
                return True
        return False

    def _has_content_click_after_latest_input(self, history: list[dict]) -> bool:
        latest_input_index = None
        for index, record in enumerate(history):
            action = record.get("action", {})
            verification = record.get("verification", {})
            if action.get("action") == "input" and verification.get("success"):
                latest_input_index = index
        if latest_input_index is None:
            return False
        for record in history[latest_input_index + 1 :]:
            action = record.get("action", {})
            if action.get("action") != "click":
                continue
            reason = (action.get("reason") or "").lower()
            if any(keyword in reason for keyword in self._content_words()) or "content" in reason or "result" in reason:
                return True
        return False

    def _last_click_was_content_like(
        self,
        state: UIState,
        last_action: AgentAction,
        history: list[dict],
    ) -> bool:
        target_id = last_action.target_id
        if target_id:
            target = self._find_element(state, target_id)
            if target and self._is_content_candidate(target):
                return True
        if history:
            reason = (history[-1].get("action", {}).get("reason") or "").lower()
            return any(keyword in reason for keyword in self._content_words())
        return False

    def _looks_like_content_detail(self, state: UIState) -> bool:
        if state.page_semantics.get("page_type") == "content_detail":
            return True

        texts = " ".join(element.text.lower() for element in state.elements if element.text)
        roles = {element.role for element in state.elements}
        has_search_context = "input_box" in roles and any(keyword in texts for keyword in self._search_words())
        has_media_area = any(self._is_large_media_candidate(element) for element in state.elements)
        has_interactions = any(keyword in texts for keyword in self._interaction_words())
        has_result_list = any(self._is_content_candidate(element) for element in state.elements)

        return has_media_area and has_interactions and not (has_search_context and has_result_list)

    def _requires_open_first_content(self, task: str) -> bool:
        lowered = task.lower()
        open_words = ("打开", "点开", "点击", "进入", "open", "click", "tap", "鎵撳紑", "鐐瑰紑", "鐐瑰嚮", "杩涘叆")
        first_words = ("第一个", "第一条", "首个", "first", "绗竴涓", "绗竴鏉", "棣栦釜")
        content_words = ("内容", "结果", "视频", "直播", "item", "result", "content", "video", "鍐呭", "缁撴灉", "瑙嗛", "鐩存挱")
        return (
            any(word in lowered for word in open_words)
            and any(word in lowered for word in first_words)
            and any(word in lowered for word in content_words)
        )

    def _mentions_search(self, task: str) -> bool:
        lowered = task.lower()
        return any(word in lowered for word in ("搜索", "搜", "查找", "查询", "search", "鎼滅储", "鏌ユ壘", "鏌ヨ"))

    def _find_element(self, state: UIState, target_id: str) -> UIElement | None:
        for element in state.elements:
            if element.id == target_id:
                return element
        return None

    def _is_content_candidate(self, element: UIElement) -> bool:
        if not element.enabled or not element.clickable:
            return False
        text = element.text.lower()
        if any(keyword in text for keyword in self._non_content_words()):
            return False
        return any(keyword in text for keyword in self._content_words()) or self._is_large_media_candidate(element)

    def _is_large_media_candidate(self, element: UIElement) -> bool:
        left, top, right, bottom = element.bbox
        width = right - left
        height = bottom - top
        return top >= 250 and width >= 500 and height >= 250

    def _content_words(self) -> tuple[str, ...]:
        return ("carditem", "内容", "视频", "直播", "content", "video", "鍗＄墖", "鍐呭", "瑙嗛", "鐩存挱")

    def _interaction_words(self) -> tuple[str, ...]:
        return ("评论", "分享", "点赞", "关注", "comment", "share", "鍏虫敞", "璇勮", "鍒嗕韩", "鐐硅禐")

    def _search_words(self) -> tuple[str, ...]:
        return ("搜索", "历史搜索", "猜你想搜", "search", "鎼滅储", "鍘嗗彶鎼滅储", "鐚滀綘鎯虫悳")

    def _non_content_words(self) -> tuple[str, ...]:
        return (
            "搜索",
            "历史",
            "猜你",
            "更多",
            "关注",
            "评论",
            "分享",
            "点赞",
            "返回",
            "清除",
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
        )
