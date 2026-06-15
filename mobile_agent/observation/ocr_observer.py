"""OCR observation collector.

The implementation uses pytesseract when it is installed and configured. If the
runtime lacks OCR dependencies, callers receive an empty result plus an error
message so the rest of the agent can continue with Accessibility Tree data.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mobile_agent.core.schema import OCRText


class OCRObserver:
    def collect(self, image_path: str | Path) -> tuple[list[OCRText], str | None]:
        try:
            return self._collect_with_tesseract(Path(image_path)), None
        except Exception as exc:
            return [], str(exc)

    def _collect_with_tesseract(self, image_path: Path) -> list[OCRText]:
        from PIL import Image
        import pytesseract
        from pytesseract import Output

        image = Image.open(image_path)
        data: dict[str, Any] = pytesseract.image_to_data(image, output_type=Output.DICT)
        results: list[OCRText] = []
        count = len(data.get("text", []))
        for index in range(count):
            text = str(data["text"][index]).strip()
            if not text:
                continue
            confidence = self._parse_confidence(data["conf"][index])
            if confidence <= 0:
                continue
            x = int(data["left"][index])
            y = int(data["top"][index])
            width = int(data["width"][index])
            height = int(data["height"][index])
            results.append(
                OCRText(
                    text=text,
                    bbox=[x, y, x + width, y + height],
                    confidence=round(confidence / 100.0, 3),
                )
            )
        return results

    def _parse_confidence(self, value: object) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

