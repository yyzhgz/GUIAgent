"""OCR observation collector.

The implementation uses pytesseract when it is installed and configured. If the
runtime lacks OCR dependencies, callers receive an empty result plus an error
message so the rest of the agent can continue with Accessibility Tree data.
"""

from __future__ import annotations

from pathlib import Path
import shutil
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

        tesseract_cmd = self._find_tesseract_cmd()
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = str(tesseract_cmd)

        image = Image.open(image_path)
        data: dict[str, Any] = pytesseract.image_to_data(
            image,
            lang=self._ocr_language(tesseract_cmd),
            output_type=Output.DICT,
        )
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

    def _find_tesseract_cmd(self) -> Path | None:
        configured = shutil.which("tesseract")
        if configured:
            return Path(configured)
        candidates = (
            Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
            Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        )
        for candidate in candidates:
            if candidate.exists():
                return candidate
        return None

    def _ocr_language(self, tesseract_cmd: Path | None) -> str:
        tessdata_dir = self._tessdata_dir(tesseract_cmd)
        if tessdata_dir and (tessdata_dir / "chi_sim.traineddata").exists():
            return "chi_sim+eng"
        return "eng"

    def _tessdata_dir(self, tesseract_cmd: Path | None) -> Path | None:
        if not tesseract_cmd:
            return None
        tessdata = tesseract_cmd.parent / "tessdata"
        return tessdata if tessdata.exists() else None
