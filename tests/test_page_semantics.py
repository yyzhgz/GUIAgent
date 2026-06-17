from mobile_agent.core.schema import UIElement
from mobile_agent.ui_state.page_semantics import infer_page_semantics


def test_infer_login_bottom_sheet_dismiss_target_from_empty_corner_icon():
    elements = [
        UIElement(
            id="e1",
            text="\u767b\u5f55\u540e\u624d\u80fd\u7ee7\u7eed\u64cd\u4f5c",
            role="text",
            bbox=[0, 1491, 1200, 1528],
            source=["accessibility"],
        ),
        UIElement(
            id="e2",
            text="\u624b\u673a\u9a8c\u8bc1\u7801\u767b\u5f55",
            role="text_button",
            bbox=[70, 1584, 1130, 1661],
            clickable=True,
            source=["accessibility"],
        ),
        UIElement(
            id="e3",
            text="",
            role="image",
            bbox=[1116, 1439, 1200, 1523],
            clickable=True,
            source=["accessibility"],
        ),
    ]

    semantics = infer_page_semantics(elements)

    assert semantics["has_popup"] is True
    assert semantics["popup_type"] == "login_required"
    assert semantics["dismiss_target_id"] == "e3"
    assert semantics["dismiss_reason"] == "top_right_empty_clickable"


def test_does_not_treat_plain_right_corner_icon_as_popup_without_popup_text():
    elements = [
        UIElement(
            id="e1",
            text="\u9996\u9875",
            role="text",
            bbox=[100, 100, 180, 140],
            source=["accessibility"],
        ),
        UIElement(
            id="e2",
            text="",
            role="image",
            bbox=[1116, 60, 1200, 144],
            clickable=True,
            source=["accessibility"],
        ),
    ]

    semantics = infer_page_semantics(elements)

    assert semantics["has_popup"] is False
    assert "dismiss_target_id" not in semantics


def test_does_not_treat_feed_ad_text_as_popup():
    elements = [
        UIElement(
            id="e1",
            text="",
            role="clickable",
            bbox=[0, 52, 955, 108],
            clickable=True,
            source=["accessibility"],
        ),
        UIElement(
            id="e2",
            text="",
            role="clickable",
            bbox=[1130, 42, 1200, 119],
            clickable=True,
            source=["accessibility"],
        ),
        UIElement(
            id="e3",
            text="\u9996\u9875",
            role="text",
            bbox=[102, 1844, 138, 1871],
            source=["accessibility"],
        ),
        UIElement(
            id="e4",
            text="\u63a8\u8350",
            role="text",
            bbox=[120, 135, 182, 180],
            source=["accessibility"],
        ),
        UIElement(
            id="e5",
            text="\u5e7f\u544a",
            role="text",
            bbox=[548, 1084, 582, 1112],
            source=["accessibility"],
        ),
    ]

    semantics = infer_page_semantics(elements)

    assert semantics["has_popup"] is False
    assert "dismiss_target_id" not in semantics


def test_does_not_treat_apex_text_as_dismiss_button():
    elements = [
        UIElement(
            id="e1",
            text="Bottom Sheet",
            role="unknown",
            bbox=[0, 1248, 1200, 1878],
            source=["accessibility"],
        ),
        UIElement(
            id="e2",
            text="Apex英雄6月主播招募 海量奖金等你来领 2026/07/03",
            role="clickable",
            bbox=[28, 1752, 1172, 1878],
            clickable=True,
            source=["accessibility"],
        ),
        UIElement(
            id="e3",
            text="",
            role="clickable",
            bbox=[1137, 1266, 1179, 1308],
            clickable=True,
            source=["accessibility"],
        ),
    ]

    semantics = infer_page_semantics(elements)

    assert semantics["has_popup"] is True
    assert semantics["dismiss_target_id"] == "e3"
    assert semantics["dismiss_reason"] == "top_right_empty_clickable"
