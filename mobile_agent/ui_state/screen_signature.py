"""Stable-ish screen signatures for state IDs."""

from __future__ import annotations

import hashlib

from mobile_agent.core.schema import UIElement


def build_screen_id(activity: str | None, elements: list[UIElement]) -> str:
    payload = "|".join(
        [
            activity or "",
            *[f"{element.text}:{element.role}:{element.bbox}" for element in elements[:20]],
        ]
    )
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:10]
    return f"screen_{digest}"

