"""DeepSeek LLM client for planning, action generation, and reflection."""

from __future__ import annotations

import http.client
import json
import os
import ssl
import time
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
        max_retries: int = 3,
        retry_backoff_seconds: float = 1.0,
    ) -> None:
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY")
        self.base_url = os.getenv("DEEPSEEK_BASE_URL", base_url).rstrip("/")
        self.model = os.getenv("DEEPSEEK_MODEL", model)
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(1, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))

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
        task_plan: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = self._chat_json(self._next_action_prompt(task, ui_state, history, app_memory, task_plan))
        actions = normalize_action_list(payload)
        return actions[0]

    def reflect(self, context: dict[str, Any]) -> dict[str, Any]:
        return self._chat_json(
            "You are a mobile GUI-agent critic. Return only JSON reflection with "
            "error_type, reason, should_retry, and optional recovery_action.\n"
            f"Context:\n{json.dumps(context, ensure_ascii=False)}"
        )

    def judge_completion(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict[str, Any]],
        task_plan: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = self._chat_json(
            self._completion_judge_prompt(task, ui_state, history, task_plan),
            system_prompt=(
                "You judge whether an Android GUI agent has finished a user task. "
                "Return JSON only: {\"complete\": true|false, \"reason\": \"...\"}. "
                "Only return complete=true if the latest UIState clearly reflects the "
                "requested end state of the task. If unsure, return complete=false."
            ),
        )
        if isinstance(payload, list):
            payload = payload[0] if payload else {}
        return payload if isinstance(payload, dict) else {}

    def decompose_task(self, task: str, ui_state: UIState) -> dict[str, Any]:
        payload = self._chat_json(
            self._task_decomposition_prompt(task, ui_state),
            system_prompt=(
                "You break an Android GUI task into an ordered list of concrete subgoals, "
                "grounded in what is actually visible on the current screen. Return JSON only: "
                "{\"subgoals\": [{\"goal\": \"...\", \"done_when\": \"...\"}, ...]}. "
                "Use at most 6 subgoals. Each done_when should describe an observable UI state, "
                "not an internal flag."
            ),
        )
        if isinstance(payload, list):
            payload = {"subgoals": payload}
        if not isinstance(payload, dict) or not isinstance(payload.get("subgoals"), list):
            return {"subgoals": []}
        return payload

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

    def _chat_json(self, prompt: str, system_prompt: str | None = None) -> dict[str, Any] | list[dict[str, Any]]:
        if not self.is_available():
            raise ModelUnavailableError("DEEPSEEK_API_KEY is not configured.")

        body = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt or (
                        "You plan Android GUI actions. Return JSON only. "
                        "Never execute ADB or device operations. Supported actions: "
                        "click, input, submit, swipe, back, home, wait, done, fail."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
        }
        data = self._post_chat(body)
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
        data = self._post_chat(body)
        return str(data["choices"][0]["message"]["content"]).strip()

    def _post_chat(self, body: dict[str, Any]) -> dict[str, Any]:
        last_error: BaseException | None = None
        for attempt in range(1, self.max_retries + 1):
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
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if 500 <= exc.code < 600 and attempt < self.max_retries:
                    last_error = exc
                    self._sleep_before_retry(attempt)
                    continue
                raise ModelUnavailableError(f"DeepSeek request failed: HTTP {exc.code} {exc.reason}") from exc
            except self._retryable_errors() as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    break
                self._sleep_before_retry(attempt)

        raise ModelUnavailableError(f"DeepSeek request failed after {self.max_retries} attempts: {last_error}") from last_error

    def _sleep_before_retry(self, attempt: int) -> None:
        if self.retry_backoff_seconds <= 0:
            return
        time.sleep(self.retry_backoff_seconds * attempt)

    def _retryable_errors(self) -> tuple[type[BaseException], ...]:
        return (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            ConnectionResetError,
            http.client.HTTPException,
            ssl.SSLError,
            json.JSONDecodeError,
            UnicodeDecodeError,
        )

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
        task_plan: dict[str, Any] | None = None,
    ) -> str:
        elements = [element.to_dict() for element in ui_state.elements[:100]]
        compact_history = history[-8:]
        return (
            "You are running an Android GUI agent loop. Decide ONLY the next action from the latest UIState. "
            "Use the task, the Task Plan, the history, and the latest UIState to figure out what stage of the "
            "task you are at (e.g. opening an app, focusing an input field, typing, submitting, opening a "
            "result, confirming a change took effect) and what the single next action should be.\n"
            "General strategies that apply to any app or task:\n"
            "- Never repeat a click/input on the same target_id whose previous verification.status was "
            "no_change; choose a different element or a different approach (scroll, back, a nearby control).\n"
            "- If the last verification.status was revisited_screen, the screen signature changed but you "
            "landed back on a screen already seen earlier in this run (e.g. a flickering/auto-refreshing "
            "surface, or a duplicate submission) -- do not treat that as forward progress; pick a different "
            "element or approach, and do not call done based on it.\n"
            "- If the UI clearly shows an empty-state message (no results, nothing found, etc.), return fail "
            "with a clear reason instead of guessing further actions.\n"
            "- After typing into a field, check whether the UI still looks like an input/suggestion surface; "
            "if so, a submit/confirm action is usually still needed before the task can progress further.\n"
            "- The Task Plan is a rough sketch you produced earlier; treat it as guidance, not a rigid script. "
            "Re-evaluate against the live screen and skip/reorder subgoals that no longer apply.\n"
            "- Only return done when the current UIState visibly reflects the requested end state of the task. "
            "If you are not confident the task is finished, keep acting instead of returning done.\n"
            "Return exactly one JSON action object, no prose. Schema: "
            "{\"action\":\"click|input|submit|swipe|back|home|wait|done|fail\","
            "\"target_id\":null,\"x\":null,\"y\":null,\"text\":null,"
            "\"reason\":\"...\",\"risk_level\":\"low|medium|high\",\"direction\":null,\"duration_ms\":300}. "
            "Prefer target_id over coordinates. Never execute ADB. Never output natural language outside JSON.\n"
            f"Task: {task}\n"
            f"Task Plan: {self._format_task_plan(task_plan)}\n"
            f"Latest UIState: {json.dumps({'screen_id': ui_state.screen_id, 'elements': elements, 'page_semantics': ui_state.page_semantics}, ensure_ascii=False)}\n"
            f"History: {json.dumps(compact_history, ensure_ascii=False)}\n"
            f"AppMemory: {json.dumps(app_memory or {}, ensure_ascii=False)}"
        )

    def _completion_judge_prompt(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict[str, Any]],
        task_plan: dict[str, Any] | None = None,
    ) -> str:
        elements = [element.to_dict() for element in ui_state.elements[:100]]
        compact_history = history[-8:]
        return (
            "Decide whether the original task below has been completed, based on the Task Plan, the action "
            "history, and the latest UIState. Return JSON only: "
            "{\"complete\": true|false, \"reason\": \"...\"}.\n"
            f"Task: {task}\n"
            f"Task Plan: {self._format_task_plan(task_plan)}\n"
            f"Latest UIState: {json.dumps({'screen_id': ui_state.screen_id, 'page_semantics': ui_state.page_semantics, 'elements': elements}, ensure_ascii=False)}\n"
            f"History: {json.dumps(compact_history, ensure_ascii=False)}"
        )

    def _task_decomposition_prompt(self, task: str, ui_state: UIState) -> str:
        elements = [element.to_dict() for element in ui_state.elements[:100]]
        return (
            "Break the task below into an ordered list of concrete subgoals, based on what is "
            "currently visible on screen (e.g. is the target app already open?). Return JSON only: "
            "{\"subgoals\": [{\"goal\": \"...\", \"done_when\": \"...\"}, ...]}.\n"
            f"Task: {task}\n"
            f"Current UIState: {json.dumps({'screen_id': ui_state.screen_id, 'elements': elements, 'page_semantics': ui_state.page_semantics}, ensure_ascii=False)}"
        )

    def _format_task_plan(self, task_plan: dict[str, Any] | None) -> str:
        subgoals = (task_plan or {}).get("subgoals") if task_plan else None
        if not subgoals:
            return "(none)"
        return json.dumps(subgoals, ensure_ascii=False)

