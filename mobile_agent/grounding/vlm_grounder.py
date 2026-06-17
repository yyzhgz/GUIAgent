"""VLM-based grounding fallback for when text/structural matching fails.

Only invoked when the planner cannot resolve a click target from the
structured UIState alone (see StepwiseLLMPlanner._maybe_ground_with_vlm) --
most steps never reach this path, so the extra screenshot round trip only
happens for the cases that actually need visual reasoning (icon-only
controls, ambiguous duplicate text, etc).

Uses a Set-of-Marks approach: clickable candidates are outlined and numbered
directly on the screenshot, and the VLM only has to pick a number -- it never
has to produce raw pixel coordinates, which keeps the prompt cheap and the
output far less error-prone than free-form localization.
"""

from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from mobile_agent.core.schema import UIElement, UIState
from mobile_agent.models.base import BaseVLMClient, ModelClientError


class VLMGrounder:
    def __init__(self, vlm_client: BaseVLMClient | None = None, max_candidates: int = 30) -> None:
        self.vlm_client = vlm_client
        self.max_candidates = max_candidates

    def ground(
        self,
        query: str,
        ui_state: UIState,
        app_memory: dict | None = None,
    ) -> UIElement | None:
        if self.vlm_client is None or not self.vlm_client.is_available():
            return None
        if not ui_state.screenshot_path or not Path(ui_state.screenshot_path).exists():
            return None

        marks = self._candidates(ui_state)
        if not marks:
            return None

        annotated_path = self._annotate_screenshot(ui_state.screenshot_path, marks)
        if annotated_path is None:
            return None

        try:
            result = self.vlm_client.ground(query, annotated_path, ui_state=ui_state, app_memory=app_memory)
        except ModelClientError:
            return None
        finally:
            self._cleanup(annotated_path)

        mark = result.get("mark")
        if not isinstance(mark, int):
            return None
        for candidate_mark, element in marks:
            if candidate_mark == mark:
                return element
        return None

    def _candidates(self, ui_state: UIState) -> list[tuple[int, UIElement]]:
        clickable = [element for element in ui_state.elements if element.enabled and element.clickable]
        clickable.sort(key=lambda element: (element.bbox[1], element.bbox[0]))
        return list(enumerate(clickable[: self.max_candidates], start=1))

    def _annotate_screenshot(self, screenshot_path: str, marks: list[tuple[int, UIElement]]) -> str | None:
        try:
            image = Image.open(screenshot_path).convert("RGB")
        except OSError:
            return None

        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=28)
        for mark, element in marks:
            left, top, right, bottom = element.bbox
            draw.rectangle([left, top, right, bottom], outline=(255, 0, 0), width=3)
            label = str(mark)
            label_top = max(0, top - 30)
            label_width = 14 * len(label) + 10
            draw.rectangle([left, label_top, left + label_width, top], fill=(255, 0, 0))
            draw.text((left + 4, label_top), label, fill=(255, 255, 255), font=font)

        output_path = self._marked_path(screenshot_path)
        image.save(output_path)
        return output_path

    def _marked_path(self, screenshot_path: str) -> str:
        path = Path(screenshot_path)
        suffix = path.suffix or ".png"
        return str(path.with_name(f"{path.stem}_marks{suffix}"))

    def _cleanup(self, path: str) -> None:
        try:
            os.remove(path)
        except OSError:
            pass
