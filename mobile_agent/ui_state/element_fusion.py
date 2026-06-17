"""Fuse Accessibility Tree elements with OCR-only text detections."""

from __future__ import annotations

from mobile_agent.core.schema import OCRText, UIElement


def bbox_area(bbox: list[int]) -> int:
    x1, y1, x2, y2 = bbox
    return max(0, x2 - x1) * max(0, y2 - y1)


def bbox_iou(left: list[int], right: list[int]) -> float:
    lx1, ly1, lx2, ly2 = left
    rx1, ry1, rx2, ry2 = right
    ix1 = max(lx1, rx1)
    iy1 = max(ly1, ry1)
    ix2 = min(lx2, rx2)
    iy2 = min(ly2, ry2)
    intersection = bbox_area([ix1, iy1, ix2, iy2])
    union = bbox_area(left) + bbox_area(right) - intersection
    if union <= 0:
        return 0.0
    return intersection / union


class ElementFusion:
    def __init__(self, overlap_threshold: float = 0.35) -> None:
        self.overlap_threshold = overlap_threshold

    def fuse(self, tree_elements: list[UIElement], ocr_texts: list[OCRText] | None = None) -> list[UIElement]:
        if not ocr_texts:
            return self._renumber(tree_elements)

        fused = [self._copy_element(element) for element in tree_elements]
        for ocr_text in ocr_texts:
            if not ocr_text.text.strip():
                continue
            matched = self._find_match(fused, ocr_text)
            if matched:
                self._merge_ocr_into_element(matched, ocr_text)
            else:
                fused.append(self._virtual_element(len(fused) + 1, ocr_text))
        self._add_inferred_ime_search_button(fused)
        return self._renumber(fused)

    def _find_match(self, elements: list[UIElement], ocr_text: OCRText) -> UIElement | None:
        normalized_ocr = self._normalize_text(ocr_text.text)
        best_match: UIElement | None = None
        best_score = 0.0
        for element in elements:
            overlap = bbox_iou(element.bbox, ocr_text.bbox)
            text_match = normalized_ocr and normalized_ocr == self._normalize_text(element.text)
            score = max(overlap, 1.0 if text_match and overlap > 0.05 else 0.0)
            if score > best_score:
                best_score = score
                best_match = element
        if best_score >= self.overlap_threshold:
            return best_match
        return None

    def _merge_ocr_into_element(self, element: UIElement, ocr_text: OCRText) -> None:
        if "ocr" not in element.source:
            element.source.append("ocr")
        if not element.text and ocr_text.text:
            element.text = ocr_text.text
        element.confidence = round(max(element.confidence, min(1.0, ocr_text.confidence)), 3)

    def _virtual_element(self, index: int, ocr_text: OCRText) -> UIElement:
        confidence = min(1.0, max(0.0, ocr_text.confidence))
        clickable = self._looks_clickable_ocr_text(ocr_text.text)
        return UIElement(
            id=f"e{index}",
            text=ocr_text.text,
            role="text_button" if clickable else "virtual_text",
            bbox=ocr_text.bbox,
            clickable=clickable,
            editable=False,
            scrollable=False,
            enabled=True,
            source=["ocr"],
            confidence=round(confidence, 3),
        )

    def _copy_element(self, element: UIElement) -> UIElement:
        return UIElement(
            id=element.id,
            text=element.text,
            role=element.role,
            bbox=list(element.bbox),
            clickable=element.clickable,
            editable=element.editable,
            scrollable=element.scrollable,
            enabled=element.enabled,
            source=list(element.source),
            confidence=element.confidence,
        )

    def _renumber(self, elements: list[UIElement]) -> list[UIElement]:
        for index, element in enumerate(elements, start=1):
            element.id = f"e{index}"
        return elements

    def _normalize_text(self, text: str) -> str:
        return "".join(text.lower().split())

    def _looks_clickable_ocr_text(self, text: str) -> bool:
        normalized = self._normalize_text(text)
        clickable_words = (
            "搜索",
            "search",
            "go",
            "enter",
            "完成",
            "前往",
            "确定",
            "提交",
        )
        return any(word in normalized for word in clickable_words)

    def _add_inferred_ime_search_button(self, elements: list[UIElement]) -> None:
        screen_width, screen_height = self._screen_size(elements)
        ime_top = screen_height * 0.85
        if any(
            self._looks_clickable_ocr_text(element.text) and element.bbox[1] >= ime_top
            for element in elements
        ):
            return
        bottom_ocr = [
            element
            for element in elements
            if "ocr" in element.source and element.bbox[1] >= ime_top
        ]
        clear_text = [
            element
            for element in bottom_ocr
            if self._normalize_text(element.text) in {"clear", "text"}
        ]
        switch_ime = [
            element
            for element in bottom_ocr
            if self._normalize_text(element.text) in {"switch", "ime"}
        ]
        if len(clear_text) < 2 or len(switch_ime) < 2:
            return
        clear_center = self._group_center_x(clear_text)
        switch_center = self._group_center_x(switch_ime)
        if switch_center <= clear_center:
            return
        center_x = int((clear_center + switch_center) / 2)
        width = int(max(140, min(320, (switch_center - clear_center) * 0.48)))
        top = max(1, min(element.bbox[1] for element in clear_text + switch_ime) - 24)
        bottom = min(screen_height, max(element.bbox[3] for element in clear_text + switch_ime) + 24)
        elements.append(
            UIElement(
                id=f"e{len(elements) + 1}",
                text="Search",
                role="text_button",
                bbox=[
                    max(0, center_x - width // 2),
                    top,
                    min(screen_width, center_x + width // 2),
                    bottom,
                ],
                clickable=True,
                editable=False,
                scrollable=False,
                enabled=True,
                source=["ocr", "inferred"],
                confidence=0.6,
            )
        )

    def _group_center_x(self, elements: list[UIElement]) -> float:
        left = min(element.bbox[0] for element in elements)
        right = max(element.bbox[2] for element in elements)
        return (left + right) / 2

    def _screen_size(self, elements: list[UIElement]) -> tuple[int, int]:
        if not elements:
            return (1200, 1920)
        return (
            max(max(element.bbox[0], element.bbox[2]) for element in elements) or 1200,
            max(max(element.bbox[1], element.bbox[3]) for element in elements) or 1920,
        )
