"""Lightweight page semantics inferred from UI elements."""

from __future__ import annotations

from mobile_agent.core.schema import UIElement


SEARCH_KEYWORDS = ("search", "\u641c\u7d22", "\u641c\u4e00\u641c", "\u67e5\u627e", "\u67e5\u8be2", "find")
DISMISSIBLE_POPUP_KEYWORDS = (
    "allow",
    "deny",
    "permission",
    "cancel",
    "ok",
    "login",
    "sign in",
    "close",
    "skip",
    "later",
    "\u5141\u8bb8",
    "\u62d2\u7edd",
    "\u53d6\u6d88",
    "\u786e\u5b9a",
    "\u767b\u5f55",
    "\u767b\u5f55\u540e",
    "\u9a8c\u8bc1\u7801\u767b\u5f55",
    "\u7528\u6237\u670d\u52a1\u534f\u8bae",
    "\u9690\u79c1\u653f\u7b56",
    "\u6743\u9650",
    "\u6388\u6743",
    "\u9752\u5c11\u5e74\u6a21\u5f0f",
    "\u5347\u7ea7",
    "\u65b0\u7248\u672c",
    "\u7a0d\u540e",
    "\u6682\u4e0d",
    "\u8df3\u8fc7",
    "\u5173\u95ed",
    # Mojibake variants seen in existing fixtures/logs.
    "鍏佽",
    "鎷掔粷",
    "鍙栨秷",
    "纭畾",
)
LOGIN_POPUP_KEYWORDS = (
    "login",
    "sign in",
    "\u767b\u5f55",
    "\u767b\u5f55\u540e",
    "\u9a8c\u8bc1\u7801\u767b\u5f55",
    "\u7528\u6237\u670d\u52a1\u534f\u8bae",
    "\u9690\u79c1\u653f\u7b56",
)
PERMISSION_POPUP_KEYWORDS = (
    "permission",
    "authorize",
    "allow",
    "deny",
    "\u6743\u9650",
    "\u6388\u6743",
    "\u5141\u8bb8",
    "\u62d2\u7edd",
)
DISMISS_TEXT_KEYWORDS = (
    "close",
    "cancel",
    "skip",
    "dismiss",
    "later",
    "not now",
    "ok",
    "x",
    "\u5173\u95ed",
    "\u53d6\u6d88",
    "\u7a0d\u540e",
    "\u6682\u4e0d",
    "\u8df3\u8fc7",
    "\u6211\u77e5\u9053\u4e86",
    "\u77e5\u9053\u4e86",
    "\u4e0d\u7528\u4e86",
    "\u00d7",
)
NO_RESULT_KEYWORDS = (
    "\u6ca1\u6709\u641c\u5230",
    "\u6ca1\u6709\u641c\u7d22\u5230",
    "\u6ca1\u6709\u627e\u5230",
    "\u65e0\u641c\u7d22\u7ed3\u679c",
    "\u65e0\u7ed3\u679c",
    "\u672a\u627e\u5230",
    "no results",
    "no matching",
    "not found",
    "濞屸剝婀侀幖婊冨煂",
    "濞屸剝婀侀幖婊呭偍閸?",
    "濞屸剝婀侀幍鎯у煂",
)
CONTENT_DETAIL_KEYWORDS = (
    "\u8bc4\u8bba",
    "\u5206\u4eab",
    "\u70b9\u8d5e",
    "\u53d1\u9001",
    "comment",
    "share",
    "閸楋紕澧?娴溿倓绨?",
    "閸楋紕澧?鐠囧嫯顔?",
)
SEARCH_CONTEXT_KEYWORDS = (
    "\u5386\u53f2\u641c\u7d22",
    "\u731c\u4f60\u60f3\u641c",
    "\u641c\u7d22",
    "search",
    "閸樺棗褰堕幖婊呭偍",
    "閻氭粈缍橀幆铏偝",
)


def infer_page_semantics(elements: list[UIElement]) -> dict:
    roles = {element.role for element in elements}
    texts = " ".join(element.text.lower() for element in elements if element.text)

    has_bottom_sheet = _has_bottom_sheet(elements)
    popup_type = _infer_popup_type(texts, has_bottom_sheet)
    has_popup_text = popup_type is not None or has_bottom_sheet
    dismiss_target = _find_dismiss_target(elements, has_popup_text)
    has_popup = popup_type is not None or dismiss_target is not None or has_bottom_sheet
    has_no_results = any(keyword.lower() in texts for keyword in NO_RESULT_KEYWORDS)
    has_search_context = "input_box" in roles and any(keyword.lower() in texts for keyword in SEARCH_CONTEXT_KEYWORDS)
    has_content_detail_markers = any(keyword.lower() in texts for keyword in CONTENT_DETAIL_KEYWORDS)

    page_type = "unknown"
    if has_search_context:
        page_type = "search_page"
    elif "input_box" in roles:
        page_type = "form_page"
    elif has_content_detail_markers and not has_search_context:
        page_type = "content_detail"
    elif "list" in roles or len(elements) > 20:
        page_type = "list_page"

    semantics = {
        "page_type": page_type,
        "has_popup": has_popup,
        "has_no_results": has_no_results,
        "element_count": len(elements),
        "main_region": "content",
    }
    if popup_type:
        semantics["popup_type"] = popup_type
    if dismiss_target:
        semantics["dismiss_target_id"] = dismiss_target.id
        semantics["dismiss_reason"] = _dismiss_reason(dismiss_target)
    return semantics


def _infer_popup_type(texts: str, has_bottom_sheet: bool = False) -> str | None:
    if any(keyword.lower() in texts for keyword in LOGIN_POPUP_KEYWORDS):
        return "login_required"
    if any(keyword.lower() in texts for keyword in PERMISSION_POPUP_KEYWORDS):
        return "permission"
    if has_bottom_sheet and any(keyword.lower() in texts for keyword in DISMISSIBLE_POPUP_KEYWORDS if keyword.lower() != "x"):
        return "dismissible"
    return None


def _find_dismiss_target(elements: list[UIElement], has_popup_text: bool) -> UIElement | None:
    text_target = _find_text_dismiss_target(elements)
    if text_target:
        return text_target
    if not has_popup_text:
        return None
    return _find_corner_dismiss_target(elements)


def _find_text_dismiss_target(elements: list[UIElement]) -> UIElement | None:
    candidates = []
    for element in elements:
        if not element.enabled or not element.clickable:
            continue
        text = element.text.strip().lower()
        if text and _is_dismiss_text(text):
            candidates.append(element)
    return _top_right_first(candidates)


def _is_dismiss_text(text: str) -> bool:
    exact_keywords = {"x", "\u00d7"}
    if text in exact_keywords:
        return True
    return any(keyword.lower() in text for keyword in DISMISS_TEXT_KEYWORDS if keyword.lower() not in exact_keywords)


def _find_corner_dismiss_target(elements: list[UIElement]) -> UIElement | None:
    screen_width, screen_height = _screen_size(elements)
    candidates = []
    for element in elements:
        if not element.enabled or not element.clickable:
            continue
        if element.text.strip():
            continue
        left, top, right, bottom = element.bbox
        width = max(0, right - left)
        height = max(0, bottom - top)
        if width == 0 or height == 0:
            continue
        squareish = 0.5 <= width / max(height, 1) <= 2.0
        small = width <= 140 and height <= 140
        right_aligned = right >= screen_width * 0.82
        not_bottom_nav = top <= screen_height * 0.9
        if squareish and small and right_aligned and not_bottom_nav:
            candidates.append(element)
    return _top_right_first(candidates)


def _has_bottom_sheet(elements: list[UIElement]) -> bool:
    screen_width, screen_height = _screen_size(elements)
    for element in elements:
        if element.text.strip().lower() != "bottom sheet":
            continue
        left, top, right, bottom = element.bbox
        wide = (right - left) >= screen_width * 0.75
        lower_half = top >= screen_height * 0.45
        reaches_bottom = bottom >= screen_height * 0.9
        if wide and lower_half and reaches_bottom:
            return True
    return False


def _top_right_first(elements: list[UIElement]) -> UIElement | None:
    if not elements:
        return None
    return sorted(elements, key=lambda item: (-item.bbox[2], item.bbox[1], item.bbox[0]))[0]


def _screen_size(elements: list[UIElement]) -> tuple[int, int]:
    if not elements:
        return (1200, 2400)
    return (
        max(max(element.bbox[2], element.bbox[0]) for element in elements) or 1200,
        max(max(element.bbox[3], element.bbox[1]) for element in elements) or 2400,
    )


def _dismiss_reason(element: UIElement) -> str:
    text = element.text.strip()
    if text:
        return f"text:{text}"
    return "top_right_empty_clickable"
