"""Task-level success checks independent from model output."""

from __future__ import annotations

from mobile_agent.core.schema import AgentAction, UIElement, UIState
from mobile_agent.models.base import BaseLLMClient, ModelClientError


class TaskSuccessChecker:
    """Infer whether a high-level task is complete from state and history.

    A couple of task templates (search, search-then-open-first-result) are
    matched with fast, deterministic rules. Any other task falls back to
    asking the model directly whether the task looks complete, so completion
    detection is not limited to the templates this checker happens to know
    about.
    """

    def __init__(self, llm_client: BaseLLMClient | None = None) -> None:
        self.llm_client = llm_client
        self._pending_model_completion = False

    def is_complete(
        self,
        task: str,
        state: UIState,
        history: list[dict],
        last_action: AgentAction | None = None,
        task_plan: dict | None = None,
    ) -> tuple[bool, str]:
        if self._requires_open_first_content(task):
            return self._opened_first_content(task, state, history, last_action)
        if self._requires_search_only(task):
            return self._completed_search_only(task, state, history)
        return self._judge_with_model(task, state, history, last_action, task_plan)

    def _judge_with_model(
        self,
        task: str,
        state: UIState,
        history: list[dict],
        last_action: AgentAction | None,
        task_plan: dict | None,
    ) -> tuple[bool, str]:
        if not self._has_made_progress(history):
            return False, "No effective action has changed the UI yet; the task is unlikely to be complete already."
        if self.llm_client is None or not self.llm_client.is_available():
            return False, "No task-level success rule matched this task, and no model is available to judge completion."

        try:
            result = self.llm_client.judge_completion(task, state, history, task_plan=task_plan)
        except ModelClientError as exc:
            return False, f"Model completion judge failed: {exc}"

        complete = bool(result.get("complete"))
        reason = str(result.get("reason") or "Model judged task completion.")

        if last_action is None:
            # The model itself just returned `done`; trust a single confirmation.
            self._pending_model_completion = False
            return complete, reason

        # Opportunistic per-step check: require two consecutive confirmations
        # before accepting it, since this runs after every successful action
        # and a single noisy judgment could end the task too early.
        if not complete:
            self._pending_model_completion = False
            return False, reason
        if self._pending_model_completion:
            self._pending_model_completion = False
            return True, reason
        self._pending_model_completion = True
        return False, f"Model judged the task complete; confirming again next step before stopping. {reason}"

    def _has_made_progress(self, history: list[dict]) -> bool:
        return any(
            record.get("verification", {}).get("status") in {"changed", "page_transition", "input_success"}
            for record in history
        )

    def _completed_search_only(
        self,
        task: str,
        state: UIState,
        history: list[dict],
    ) -> tuple[bool, str]:
        if not self._has_successful_input(history):
            return False, "Search text has not been input successfully yet."
        if not self._has_successful_submit_after_latest_input(history):
            return False, "Search has not been submitted successfully after the latest input."

        query = self._latest_successful_input_text(history)
        if query and not self._text_appears(state, query):
            return False, "Search was submitted, but the searched query is not visible in the current UI."

        return True, "Search query was input and submitted successfully."

    def _opened_first_content(
        self,
        task: str,
        state: UIState,
        history: list[dict],
        last_action: AgentAction | None,
    ) -> tuple[bool, str]:
        if self._mentions_search(task) and not self._has_successful_input(history):
            return False, "Search text has not been input successfully yet."
        if self._mentions_search(task) and not self._has_successful_submit_after_latest_input(history):
            return False, "Search has not been submitted successfully after the latest input."
        if self._mentions_search(task) and not self._has_content_click_after_latest_input(history):
            return False, "No content/result click has happened after the latest successful search input."
        if last_action is not None and last_action.action.value != "click":
            return False, "Last action did not attempt to open content."
        if last_action is not None and not self._last_click_was_content_like(state, last_action, history):
            return False, "Last click is not confidently tied to a content item."
        if self._looks_like_content_detail(state):
            return True, "Current UI looks like an opened content/detail page."
        return False, "Current UI still looks like a search/results surface."

    def _has_successful_input(self, history: list[dict]) -> bool:
        for record in history:
            action = record.get("action", {})
            verification = record.get("verification", {})
            if action.get("action") == "input" and verification.get("success") and verification.get("status") == "input_success":
                    return True
        return False

    def _latest_successful_input_text(self, history: list[dict]) -> str | None:
        for record in reversed(history):
            action = record.get("action", {})
            verification = record.get("verification", {})
            if action.get("action") == "input" and verification.get("success") and verification.get("status") == "input_success":
                text = action.get("text")
                return str(text) if text else None
        return None

    def _has_successful_submit_after_latest_input(self, history: list[dict]) -> bool:
        latest_input_index = self._latest_successful_input_index(history)
        if latest_input_index is None:
            return False
        for record in history[latest_input_index + 1 :]:
            if self._is_successful_search_submit_record(record):
                return True
        return False

    def _is_successful_search_submit_record(self, record: dict) -> bool:
        if not record.get("result", {}).get("success"):
            return False
        if not record.get("verification", {}).get("success"):
            return False
        action = record.get("action", {})
        action_type = action.get("action")
        if action_type == "submit":
            return True
        if action_type != "click":
            return False
        reason = (action.get("reason") or "").lower()
        return any(
            phrase in reason
            for phrase in (
                "visible/ocr search control",
                "visible submit/search control",
                "submit/search control",
                "keyboard search button",
                "search button",
                "search control",
                "搜索按钮",
                "搜索控件",
            )
        )

    def _has_content_click_after_latest_input(self, history: list[dict]) -> bool:
        latest_input_index = self._latest_successful_input_index(history)
        if latest_input_index is None:
            return False
        for record in history[latest_input_index + 1 :]:
            action = record.get("action", {})
            if action.get("action") != "click":
                continue
            reason = (action.get("reason") or "").lower()
            if any(keyword in reason for keyword in self._content_words()):
                return True
        return False

    def _latest_successful_input_index(self, history: list[dict]) -> int | None:
        latest_input_index = None
        for index, record in enumerate(history):
            action = record.get("action", {})
            verification = record.get("verification", {})
            if action.get("action") == "input" and verification.get("success") and verification.get("status") == "input_success":
                latest_input_index = index
        return latest_input_index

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
        if (
            any(word in lowered for word in self._plain_open_words())
            and any(word in lowered for word in self._plain_first_words())
            and any(word in lowered for word in self._plain_content_words())
        ):
            return True
        return (
            any(word in lowered for word in self._open_words())
            and any(word in lowered for word in self._first_words())
            and any(word in lowered for word in self._content_words())
        )

    def _requires_search_only(self, task: str) -> bool:
        if not self._mentions_search(task):
            return False
        if self._requires_open_first_content(task):
            return False
        lowered = task.lower()
        field_only_phrases = ("搜索框", "搜索栏", "搜索输入", "search box", "search bar", "search field", "search input")
        if any(phrase in lowered for phrase in field_only_phrases) and any(word in lowered for word in ("输入", "填入", "键入", "input", "type")):
            return False
        return True

    def _mentions_search(self, task: str) -> bool:
        lowered = task.lower()
        if any(word in lowered for word in self._plain_search_words()):
            return True
        return any(word in lowered for word in self._search_words())

    def _find_element(self, state: UIState, target_id: str) -> UIElement | None:
        for element in state.elements:
            if element.id == target_id:
                return element
        return None

    def _text_appears(self, state: UIState, text: str) -> bool:
        needle = "".join(text.lower().split())
        return any(needle in "".join(element.text.lower().split()) for element in state.elements if element.text)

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

    def _plain_open_words(self) -> tuple[str, ...]:
        return ("打开", "点开", "点击", "进入", "open", "click", "tap")

    def _plain_first_words(self) -> tuple[str, ...]:
        return ("第一个", "第一条", "第一项", "首个", "first")

    def _plain_content_words(self) -> tuple[str, ...]:
        return ("内容", "结果", "视频", "直播", "帖子", "笔记", "item", "result", "content", "video")

    def _plain_search_words(self) -> tuple[str, ...]:
        return ("搜索", "搜", "查找", "查询", "search")

    def _open_words(self) -> tuple[str, ...]:
        return ("打开", "点开", "点击", "进入", "open", "click", "tap")

    def _first_words(self) -> tuple[str, ...]:
        return ("第一个", "第一条", "第一项", "首个", "first")

    def _content_words(self) -> tuple[str, ...]:
        return ("carditem", "内容", "结果", "视频", "直播", "帖子", "content", "result", "video")

    def _interaction_words(self) -> tuple[str, ...]:
        return ("评论", "分享", "点赞", "关注", "comment", "share")

    def _search_words(self) -> tuple[str, ...]:
        return ("搜索", "搜", "查找", "查询", "历史搜索", "猜你想搜", "search")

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
        )
