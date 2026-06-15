from mobile_agent.core.schema import ActionType, AgentAction, UIElement, UIState
from mobile_agent.verification.task_success import TaskSuccessChecker


def detail_state():
    return UIState(
        screen_id="detail",
        page_semantics={"page_type": "content_detail"},
        elements=[
            UIElement(id="e1", text="评论", role="text", bbox=[0, 0, 100, 40], source=["accessibility"]),
            UIElement(id="e2", text="分享", role="text", bbox=[0, 40, 100, 80], source=["accessibility"]),
        ],
    )


def test_search_open_task_requires_content_click_after_input():
    history = [
        {
            "action": {"action": "input", "text": "虎牙微凉"},
            "verification": {"success": True, "status": "changed"},
        }
    ]

    ok, reason = TaskSuccessChecker().is_complete(
        "搜索虎牙微凉，点开第一个内容",
        detail_state(),
        history,
        AgentAction(action=ActionType.CLICK, target_id="e1", reason="random detail click"),
    )

    assert ok is False
    assert "after the latest successful search input" in reason


def test_search_open_task_accepts_detail_after_result_content_click():
    history = [
        {
            "action": {"action": "input", "text": "虎牙微凉"},
            "verification": {"success": True, "status": "changed"},
        },
        {
            "action": {"action": "click", "target_id": "e3", "reason": "Click first search result content card."},
            "verification": {"success": True, "status": "page_transition"},
        },
    ]

    ok, reason = TaskSuccessChecker().is_complete(
        "搜索虎牙微凉，点开第一个内容",
        detail_state(),
        history,
        AgentAction(action=ActionType.CLICK, target_id="e3", reason="Click first search result content card."),
    )

    assert ok is True
    assert "detail page" in reason
