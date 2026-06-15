"""JSON extraction helpers for model responses."""

from __future__ import annotations

import json
from typing import Any

from mobile_agent.models.base import ModelOutputError


def extract_json_object(text: str) -> dict[str, Any] | list[dict[str, Any]]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    start_candidates = [index for index in (cleaned.find("{"), cleaned.find("[")) if index != -1]
    if not start_candidates:
        raise ModelOutputError("Model response does not contain JSON.")
    start = min(start_candidates)
    end = max(cleaned.rfind("}"), cleaned.rfind("]"))
    if end <= start:
        raise ModelOutputError("Model response contains incomplete JSON.")
    try:
        return json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ModelOutputError(f"Failed to parse model JSON: {exc}") from exc


def normalize_action_list(payload: dict[str, Any] | list[dict[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    if "actions" in payload and isinstance(payload["actions"], list):
        return payload["actions"]
    if "action" in payload:
        return [payload]
    raise ModelOutputError("Model JSON must contain an action object or actions list.")

