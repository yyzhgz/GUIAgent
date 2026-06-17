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


def search_result_state():
    return UIState(
        screen_id="search_results",
        elements=[
            UIElement(
                id="e1",
                text="鎼滅储, Agent",
                role="input_box",
                bbox=[133, 52, 1749, 108],
                clickable=True,
                editable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e2",
                text="鎼滅储",
                role="button",
                bbox=[1840, 42, 1892, 119],
                clickable=True,
                source=["accessibility", "ocr"],
            ),
        ],
    )


def successful_search_history():
    return [
        {
            "action": {"action": "input", "text": "Agent"},
            "verification": {"success": True, "status": "input_success"},
        },
        {
            "action": {"action": "submit", "target_id": "e1"},
            "result": {"success": True},
            "verification": {"success": True, "status": "page_transition"},
        },
    ]


def test_search_only_task_completes_after_verified_submit():
    ok, reason = TaskSuccessChecker().is_complete(
        "\u70b9\u5f00\u5c0f\u7ea2\u4e66\uff0c\u641c\u7d22Agent",
        search_result_state(),
        successful_search_history(),
        AgentAction(action=ActionType.SUBMIT, target_id="e1", reason="submit search"),
    )

    assert ok is True
    assert "submitted successfully" in reason


def test_search_only_task_still_requires_submit():
    history = [
        {
            "action": {"action": "input", "text": "Agent"},
            "verification": {"success": True, "status": "input_success"},
        }
    ]

    ok, reason = TaskSuccessChecker().is_complete(
        "\u70b9\u5f00\u5c0f\u7ea2\u4e66\uff0c\u641c\u7d22Agent",
        search_result_state(),
        history,
        AgentAction(action=ActionType.INPUT, target_id="e1", text="Agent", reason="input search"),
    )

    assert ok is False
    assert "Search has not been submitted" in reason


def test_click_search_box_and_input_task_is_not_treated_as_search_only():
    ok, reason = TaskSuccessChecker().is_complete(
        "\u70b9\u51fb\u641c\u7d22\u6846\u5e76\u8f93\u5165\u5496\u5561",
        search_result_state(),
        successful_search_history(),
        AgentAction(action=ActionType.SUBMIT, target_id="e1", reason="submit search"),
    )

    assert ok is False
    assert "No task-level success rule" in reason


def test_search_open_task_requires_content_click_after_input():
    history = [
        {
            "action": {"action": "input", "text": "虎牙微凉"},
            "verification": {"success": True, "status": "input_success"},
        }
    ]

    ok, reason = TaskSuccessChecker().is_complete(
        "搜索虎牙微凉，点开第一个内容",
        detail_state(),
        history,
        AgentAction(action=ActionType.CLICK, target_id="e1", reason="random detail click"),
    )

    assert ok is False
    assert "Search has not been submitted successfully" in reason


def test_search_open_task_accepts_detail_after_result_content_click():
    history = [
        {
            "action": {"action": "input", "text": "虎牙微凉"},
            "verification": {"success": True, "status": "input_success"},
        },
        {
            "action": {"action": "submit", "target_id": "e1"},
            "result": {"success": True},
            "verification": {"success": True, "status": "page_transition"},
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


def test_search_open_task_accepts_search_button_click_as_submit():
    history = [
        {
            "action": {"action": "input", "text": "虎牙微凉"},
            "verification": {"success": True, "status": "input_success"},
        },
        {
            "action": {"action": "click", "target_id": "e117", "reason": "Fallback: click visible/OCR search control e117."},
            "result": {"success": True},
            "verification": {"success": True, "status": "page_transition"},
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


def test_search_open_task_rejects_unverified_submit():
    history = [
        {
            "action": {"action": "input", "text": "虎牙微凉"},
            "verification": {"success": True, "status": "input_success"},
        },
        {
            "action": {"action": "submit", "target_id": "e1"},
            "result": {"success": True},
            "verification": {"success": False, "status": "search_not_submitted"},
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

    assert ok is False
    assert "Search has not been submitted successfully" in reason


def test_search_open_task_rejects_changed_input_without_visible_text():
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

    assert ok is False
    assert "Search text has not been input successfully" in reason
