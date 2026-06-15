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
        return UIElement(
            id=f"e{index}",
            text=ocr_text.text,
            role="virtual_text",
            bbox=ocr_text.bbox,
            clickable=False,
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

