"""Qwen-VL client placeholder.

VLM grounding is intentionally not enabled in the first integrated model phase.
The project currently prioritizes Accessibility Tree + OCR + RuleGrounder for
grounding. This class preserves the interface for a later implementation.
"""

from __future__ import annotations

from typing import Any

from mobile_agent.core.schema import UIState
from mobile_agent.models.base import BaseVLMClient, ModelUnavailableError


class QwenVLClient(BaseVLMClient):
    def __init__(self, api_key: str | None = None, model: str = "qwen-vl-plus") -> None:
        self.api_key = api_key
        self.model = model

    def is_available(self) -> bool:
        return False

    def ground(
        self,
        task: str,
        screenshot_path: str,
        ui_state: UIState | None = None,
        app_memory: dict | None = None,
    ) -> dict[str, Any]:
        raise ModelUnavailableError("QwenVLClient is a TODO placeholder; set vlm.enabled=false for now.")

