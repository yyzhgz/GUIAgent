"""Lightweight app exploration and memory extraction."""

from __future__ import annotations

from mobile_agent.core.schema import UIElement, UIState


class Explorer:
    def explore(self, ui_state: UIState) -> dict:
        search_entries = self._search_entries(ui_state)
        tabs = self._bottom_tabs(ui_state)
        popups = self._popup_controls(ui_state)
        lists = [element.to_dict() for element in ui_state.elements if element.role in {"list", "scroll_container"}]

        return {
            "app_package": ui_state.app_package,
            "activity": ui_state.activity,
            "screen_id": ui_state.screen_id,
            "page_semantics": ui_state.page_semantics,
            "home": {
                "search_entries": search_entries,
                "tabs": tabs,
                "popup_controls": popups,
                "list_regions": lists,
                "element_count": len(ui_state.elements),
            },
            "known_screens": [
                {
                    "screen_id": ui_state.screen_id,
                    "activity": ui_state.activity,
                    "page_type": ui_state.page_semantics.get("page_type", "unknown"),
                    "element_count": len(ui_state.elements),
                }
            ],
        }

    def _search_entries(self, ui_state: UIState) -> list[dict]:
        keywords = ("search", "搜索", "搜一搜", "查询", "查找")
        entries = []
        for element in ui_state.elements:
            text = element.text.lower()
            is_search_role = element.role in {"input_box", "text_button", "button", "clickable"}
            is_search_text = any(keyword.lower() in text for keyword in keywords)
            if element.enabled and (element.role == "input_box" or (element.clickable and is_search_role and is_search_text)):
                entries.append(element.to_dict())
        return entries

    def _bottom_tabs(self, ui_state: UIState) -> list[dict]:
        if not ui_state.elements:
            return []
        max_bottom = max(element.bbox[3] for element in ui_state.elements)
        threshold = max_bottom * 0.82
        tabs = []
        for element in ui_state.elements:
            if not element.enabled or not element.clickable:
                continue
            if element.role in {"tab", "text_button", "button", "clickable"} and element.bbox[1] >= threshold:
                tabs.append(element.to_dict())
        return tabs

    def _popup_controls(self, ui_state: UIState) -> list[dict]:
        if not ui_state.page_semantics.get("has_popup", False):
            return []
        keywords = ("关闭", "取消", "确定", "允许", "拒绝", "close", "cancel", "ok", "allow", "deny")
        controls = []
        for element in ui_state.elements:
            text = element.text.lower()
            if element.enabled and element.clickable and any(keyword.lower() in text for keyword in keywords):
                controls.append(element.to_dict())
        return controls

