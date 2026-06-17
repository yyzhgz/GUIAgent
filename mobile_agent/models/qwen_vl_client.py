"""Qwen-VL client for screenshot-based grounding.

Used only as a fallback when text/structural grounding cannot confidently
resolve a target element (see mobile_agent/grounding/vlm_grounder.py). Talks
to DashScope's OpenAI-compatible multimodal endpoint over plain urllib, the
same style as DeepSeekClient, so no extra SDK dependency is required.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from mobile_agent.core.schema import UIState
from mobile_agent.models.base import BaseVLMClient, ModelUnavailableError
from mobile_agent.models.json_utils import extract_json_object


class QwenVLClient(BaseVLMClient):
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1",
        model: str = "qwen-vl-plus",
        timeout_seconds: int = 30,
        max_retries: int = 2,
        retry_backoff_seconds: float = 1.0,
    ) -> None:
        self.api_key = api_key or os.getenv("QWEN_API_KEY")
        self.base_url = (os.getenv("QWEN_BASE_URL") or base_url).rstrip("/")
        self.model = os.getenv("QWEN_MODEL", model)
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(1, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))

    def is_available(self) -> bool:
        return bool(self.api_key)

    def ground(
        self,
        task: str,
        screenshot_path: str,
        ui_state: UIState | None = None,
        app_memory: dict | None = None,
    ) -> dict[str, Any]:
        if not self.is_available():
            raise ModelUnavailableError("QWEN_API_KEY is not configured.")

        image_data_url = self._image_data_url(screenshot_path)
        body = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You ground a natural-language target onto a numbered UI element in a "
                        "mobile screenshot. Each candidate element is outlined with a numbered "
                        "box. Pick the single number whose box best matches the target. Return "
                        "JSON only: {\"mark\": <int>, \"reason\": \"...\"}. If none of the boxes "
                        "match, return {\"mark\": null, \"reason\": \"...\"}."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": image_data_url}},
                        {"type": "text", "text": f"Target: {task}"},
                    ],
                },
            ],
            "temperature": 0,
        }
        data = self._post_chat(body)
        content = data["choices"][0]["message"]["content"]
        payload = extract_json_object(content)
        if isinstance(payload, list):
            payload = payload[0] if payload else {}
        return payload if isinstance(payload, dict) else {}

    def _image_data_url(self, screenshot_path: str) -> str:
        path = Path(screenshot_path)
        suffix = path.suffix.lstrip(".").lower() or "png"
        media_type = "jpeg" if suffix in {"jpg", "jpeg"} else suffix
        encoded = base64.standard_b64encode(path.read_bytes()).decode("ascii")
        return f"data:image/{media_type};base64,{encoded}"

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
                raise ModelUnavailableError(f"Qwen-VL request failed: HTTP {exc.code} {exc.reason}") from exc
            except self._retryable_errors() as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    break
                self._sleep_before_retry(attempt)

        raise ModelUnavailableError(f"Qwen-VL request failed after {self.max_retries} attempts: {last_error}") from last_error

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
            json.JSONDecodeError,
            UnicodeDecodeError,
        )
