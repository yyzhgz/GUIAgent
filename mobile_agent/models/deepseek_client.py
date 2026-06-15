"""DeepSeek LLM client for planning, action generation, and reflection."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from mobile_agent.core.schema import UIState
from mobile_agent.models.base import BaseLLMClient, ModelUnavailableError
from mobile_agent.models.json_utils import extract_json_object, normalize_action_list


class DeepSeekClient(BaseLLMClient):
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://api.deepseek.com/v1",
        model: str = "deepseek-chat",
        timeout_seconds: int = 30,
    ) -> None:
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY")
        self.base_url = os.getenv("DEEPSEEK_BASE_URL", base_url).rstrip("/")
        self.model = os.getenv("DEEPSEEK_MODEL", model)
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        return bool(self.api_key)

    def plan_actions(self, task: str, ui_state: UIState, app_memory: dict | None = None) -> list[dict[str, Any]]:
        prompt = self._planning_prompt(task, ui_state, app_memory)
        payload = self._chat_json(prompt)
        return normalize_action_list(payload)

    def generate_action(self, prompt: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = self._chat_json(self._single_action_prompt(prompt, context or {}))
        actions = normalize_action_list(payload)
        return actions[0]

    def decide_next_action(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict[str, Any]],
        app_memory: dict | None = None,
    ) -> dict[str, Any]:
        payload = self._chat_json(self._next_action_prompt(task, ui_state, history, app_memory))
        actions = normalize_action_list(payload)
        return actions[0]

    def reflect(self, context: dict[str, Any]) -> dict[str, Any]:
        return self._chat_json(
            "You are a mobile GUI-agent critic. Return only JSON reflection with "
            "error_type, reason, should_retry, and optional recovery_action.\n"
            f"Context:\n{json.dumps(context, ensure_ascii=False)}"
        )

    def chat(self, message: str, context: dict[str, Any] | None = None) -> str:
        if not self.is_available():
            raise ModelUnavailableError("DEEPSEEK_API_KEY is not configured.")
        context = context or {}
        prompt = (
            "You are a conversational Android GUI agent. Answer the user in concise Chinese. "
            "You may describe observations and execution progress, but never claim to have executed "
            "ADB/device operations unless the execution result says so.\n"
            f"User: {message}\n"
            f"Context: {json.dumps(context, ensure_ascii=False)}"
        )
        return self._chat_text(prompt)

    def _chat_json(self, prompt: str) -> dict[str, Any] | list[dict[str, Any]]:
        if not self.is_available():
            raise ModelUnavailableError("DEEPSEEK_API_KEY is not configured.")

        body = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You plan Android GUI actions. Return JSON only. "
                        "Never execute ADB or device operations. Supported actions: "
                        "click, input, submit, swipe, back, home, wait, done, fail."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ModelUnavailableError(f"DeepSeek request failed: {exc}") from exc

        content = data["choices"][0]["message"]["content"]
        return extract_json_object(content)

    def _chat_text(self, prompt: str) -> str:
        if not self.is_available():
            raise ModelUnavailableError("DEEPSEEK_API_KEY is not configured.")

        body = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a helpful mobile GUI agent assistant. Reply in concise Chinese.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ModelUnavailableError(f"DeepSeek request failed: {exc}") from exc

        return str(data["choices"][0]["message"]["content"]).strip()

    def _planning_prompt(self, task: str, ui_state: UIState, app_memory: dict | None) -> str:
        elements = [element.to_dict() for element in ui_state.elements[:80]]
        return (
            "Given the task and UIState, produce JSON with an actions array. "
            "Each action must follow this schema: "
            "{\"action\":\"click|input|submit|swipe|back|home|wait|done|fail\","
            "\"target_id\":null,\"x\":null,\"y\":null,\"text\":null,"
            "\"reason\":\"...\",\"risk_level\":\"low|medium|high\"}. "
            "Use submit after text is typed into a search field but the UI still shows search/history/suggestions. "
            "Prefer target_id over raw coordinates when possible. Do not include prose.\n"
            f"Task: {task}\n"
            f"UIState: {json.dumps({'screen_id': ui_state.screen_id, 'elements': elements}, ensure_ascii=False)}\n"
            f"AppMemory: {json.dumps(app_memory or {}, ensure_ascii=False)}"
        )

    def _single_action_prompt(self, prompt: str, context: dict[str, Any]) -> str:
        return (
            "Return exactly one JSON action object. Do not include prose.\n"
            f"Prompt: {prompt}\nContext: {json.dumps(context, ensure_ascii=False)}"
        )

    def _next_action_prompt(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict[str, Any]],
        app_memory: dict | None,
    ) -> str:
        elements = [element.to_dict() for element in ui_state.elements[:100]]
        compact_history = history[-8:]
        progress_summary = self._progress_summary(task, ui_state, history)
        return (
            "You are running an Android GUI agent loop. Decide ONLY the next action from the latest UIState. "
            "Use the history to avoid repeating failed actions. If the task is complete, return done. "
            "The Progress Summary is authoritative: follow its next_required_stage and forbidden_actions. "
            "Never repeat a click target whose previous verification.status was no_change; choose a different control. "
            "If the UI says there are no results, no matching songs/items, or page_semantics.has_no_results is true, "
            "return fail with a clear reason. Do not click the search query text, clear-query icon, or input field as if it were a result. "
            "If a search query is already typed but the latest UIState still contains a search input plus history/suggestion/search context, "
            "return submit with the search input target_id before clicking any result/content card. "
            "If the task asks to open/click the first result/content/video/item, do not return done after only typing the query; "
            "you must click a real result/content card first, and only return done when the latest page looks like the actual content/detail page, "
            "not a search/history/suggestion page. "
            "Return exactly one JSON action object, no prose. Schema: "
            "{\"action\":\"click|input|submit|swipe|back|home|wait|done|fail\","
            "\"target_id\":null,\"x\":null,\"y\":null,\"text\":null,"
            "\"reason\":\"...\",\"risk_level\":\"low|medium|high\",\"direction\":null,\"duration_ms\":300}. "
            "Prefer target_id over coordinates. Never execute ADB. Never output natural language outside JSON.\n"
            f"Task: {task}\n"
            f"Latest UIState: {json.dumps({'screen_id': ui_state.screen_id, 'elements': elements, 'page_semantics': ui_state.page_semantics}, ensure_ascii=False)}\n"
            f"Progress Summary: {progress_summary}\n"
            f"History: {json.dumps(compact_history, ensure_ascii=False)}\n"
            f"AppMemory: {json.dumps(app_memory or {}, ensure_ascii=False)}"
        )

    def _progress_summary(self, task: str, ui_state: UIState, history: list[dict[str, Any]]) -> str:
        query = self._extract_search_query(task)
        wants_search = bool(query) or any(word in task.lower() for word in ("搜索", "搜", "search"))
        wants_first_content = any(word in task.lower() for word in ("第一个", "第一条", "首个", "first")) and any(
            word in task.lower() for word in ("内容", "结果", "视频", "直播", "content", "result", "video")
        )
        has_input = any(
            record.get("action", {}).get("action") == "input" and record.get("verification", {}).get("success")
            for record in history
        )
        has_submit = any(record.get("action", {}).get("action") == "submit" and record.get("result", {}).get("success") for record in history)
        content_click_after_input = False
        latest_input_index = None
        for index, record in enumerate(history):
            if record.get("action", {}).get("action") == "input" and record.get("verification", {}).get("success"):
                latest_input_index = index
        if latest_input_index is not None:
            for record in history[latest_input_index + 1 :]:
                action = record.get("action", {})
                reason = (action.get("reason") or "").lower()
                if action.get("action") == "click" and any(word in reason for word in ("content", "result", "内容", "结果", "carditem")):
                    content_click_after_input = True

        failed_targets = [
            record.get("action", {}).get("target_id")
            for record in history
            if record.get("verification", {}).get("status") == "no_change" and record.get("action", {}).get("target_id")
        ]
        page_type = ui_state.page_semantics.get("page_type", "unknown")
        if wants_search and not has_input:
            next_stage = f"find_search_entry_and_input_query({query or 'unknown query'})"
            forbidden = "Do not click feed/recommendation/content cards. Do not return done."
        elif wants_search and has_input and not has_submit:
            next_stage = "submit_search_or_wait_for_result_page"
            forbidden = "Do not click history chips or feed cards before submitting if the page still shows search/history context."
        elif wants_first_content and not content_click_after_input:
            next_stage = "click_first_search_result_content"
            forbidden = "Do not return done until a result/content item has been clicked after the search input."
        else:
            next_stage = "verify_current_page_matches_goal_then_done"
            forbidden = "Return done only if current UI matches the requested searched content."

        return (
            f"Original request: {task}. Current page_type={page_type}. "
            f"Extracted search query={query!r}. Search input done={has_input}. Search submit done={has_submit}. "
            f"Content click after input={content_click_after_input}. Failed click target_ids={failed_targets}. "
            f"next_required_stage={next_stage}. forbidden_actions={forbidden}"
        )

    def _extract_search_query(self, task: str) -> str | None:
        quoted = re.search(r"[\"'“”‘’]([^\"'“”‘’]+)[\"'“”‘’]", task)
        if quoted:
            return self._clean_query(quoted.group(1))
        for marker in ("输入", "type", "搜索", "查找", "查询", "search for", "search"):
            lowered = task.lower()
            marker_lower = marker.lower()
            index = lowered.find(marker_lower)
            if index >= 0:
                return self._clean_query(task[index + len(marker) :])
        return None

    def _clean_query(self, text: str) -> str | None:
        text = text.strip(" \t\r\n,.;:!?，。；：！？\"'“”‘’")
        for marker in ("并输入", "输入", "，点开", "，打开", "，点击", "点开第一", "打开第一", "点击第一", "第一个", "第一条", "首个", "并", "然后", "再", " and ", " then ", " open ", " click "):
            index = text.find(marker)
            if index >= 0:
                text = text[:index]
        return text.strip(" \t\r\n,.;:!?，。；：！？\"'“”‘’") or None
