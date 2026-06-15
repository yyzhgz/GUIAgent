"""Rule-based grounding for common mobile UI controls."""

from __future__ import annotations

from mobile_agent.core.schema import UIElement, UIState


SEARCH_KEYWORDS = ("search", "搜索", "搜一搜", "查找", "查询", "请输入", "音乐人", "歌曲", "keyword")
SUBMIT_KEYWORDS = ("search", "搜索", "提交", "确定", "完成", "go", "enter")
BACK_KEYWORDS = ("back", "返回")


class RuleGrounder:
    def __init__(self, app_memory: dict | None = None) -> None:
        self.app_memory = app_memory or {}

    def find_search_box(self, ui_state: UIState) -> UIElement | None:
        candidates = [element for element in ui_state.elements if element.enabled]

        memory_match = self._find_memory_search_entry(ui_state)
        if memory_match:
            return memory_match

        for element in candidates:
            if element.role == "input_box" and self._contains_any(element.text, SEARCH_KEYWORDS):
                return element

        for element in candidates:
            if element.role == "input_box":
                return element

        for element in candidates:
            if self._contains_any(element.text, SEARCH_KEYWORDS) and element.clickable:
                return element

        top_bar = self._find_top_search_like_control(ui_state)
        if top_bar is not None:
            return top_bar

        return None

    def find_submit_control(self, ui_state: UIState) -> UIElement | None:
        for element in ui_state.elements:
            if not element.enabled:
                continue
            if element.role in {"button", "text_button", "clickable"} and self._contains_any(element.text, SUBMIT_KEYWORDS):
                return element
        return None

    def find_back_control(self, ui_state: UIState) -> UIElement | None:
        for element in ui_state.elements:
            if element.enabled and element.clickable and self._contains_any(element.text, BACK_KEYWORDS):
                return element
        return None

    def _contains_any(self, text: str, keywords: tuple[str, ...]) -> bool:
        normalized = text.lower()
        return any(keyword.lower() in normalized for keyword in keywords)

    def _find_memory_search_entry(self, ui_state: UIState) -> UIElement | None:
        entries = self.app_memory.get("home", {}).get("search_entries", [])
        remembered_ids = {entry.get("id") for entry in entries if entry.get("id")}
        remembered_texts = {entry.get("text") for entry in entries if entry.get("text")}
        for element in ui_state.elements:
            if element.id in remembered_ids:
                return element
        for element in ui_state.elements:
            if element.text and element.text in remembered_texts:
                return element
        return None

    def _find_top_search_like_control(self, ui_state: UIState) -> UIElement | None:
        page_text = " ".join(element.text.lower() for element in ui_state.elements if element.text)
        if not any(keyword in page_text for keyword in ("首页", "推荐", "热门", "home", "recommend")):
            return None
        candidates = []
        for element in ui_state.elements:
            if not element.enabled or not element.clickable:
                continue
            left, top, right, bottom = element.bbox
            width = right - left
            height = bottom - top
            if top <= 140 and width >= 300 and 30 <= height <= 100:
                candidates.append(element)
        return sorted(candidates, key=lambda item: (item.bbox[1], item.bbox[0]))[0] if candidates else None
