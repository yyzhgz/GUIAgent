"""Lightweight page semantics inferred from UI elements."""

from __future__ import annotations

from mobile_agent.core.schema import UIElement


SEARCH_KEYWORDS = ("search", "搜索", "搜一搜", "查找", "查询", "find")
POPUP_KEYWORDS = ("allow", "deny", "permission", "cancel", "ok", "允许", "拒绝", "取消", "确定")
NO_RESULT_KEYWORDS = (
    "没有搜到",
    "没有搜索到",
    "没有找到",
    "无搜索结果",
    "无结果",
    "未找到",
    "no results",
    "no matching",
    "not found",
    "娌℃湁鎼滃埌",
    "娌℃湁鎼滅储鍒",
    "娌℃湁鎵惧埌",
)
CONTENT_DETAIL_KEYWORDS = (
    "评论",
    "分享",
    "点赞",
    "发送",
    "comment",
    "share",
    "鍗＄墖-浜や簰",
    "鍗＄墖-璇勮",
)
SEARCH_CONTEXT_KEYWORDS = ("历史搜索", "猜你想搜", "搜索", "search", "鍘嗗彶鎼滅储", "鐚滀綘鎯虫悳")


def infer_page_semantics(elements: list[UIElement]) -> dict:
    roles = {element.role for element in elements}
    texts = " ".join(element.text.lower() for element in elements if element.text)

    has_popup = any(keyword.lower() in texts for keyword in POPUP_KEYWORDS)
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

    return {
        "page_type": page_type,
        "has_popup": has_popup,
        "has_no_results": has_no_results,
        "element_count": len(elements),
        "main_region": "content",
    }
