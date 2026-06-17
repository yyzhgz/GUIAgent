from mobile_agent.core.schema import ActionType, AgentAction, ExecutionResult, UIElement, UIState
from mobile_agent.verification.state_diff import StateDiff
from mobile_agent.verification.verifier import Verifier


def make_state(screen_id="screen_1", activity="Main", texts=None, has_popup=False):
    texts = texts or ["Search"]
    return UIState(
        screen_id=screen_id,
        activity=activity,
        elements=[
            UIElement(
                id=f"e{index}",
                text=text,
                role="text",
                bbox=[0, index * 10, 100, index * 10 + 10],
                source=["accessibility"],
            )
            for index, text in enumerate(texts, start=1)
        ],
        page_semantics={"has_popup": has_popup},
    )


def ok_result(action):
    return ExecutionResult(True, action, "executed", "ok", executed=True)


def test_state_diff_detects_added_and_removed_texts():
    diff = StateDiff().compare(make_state(texts=["A", "B"]), make_state(texts=["B", "C"]))

    assert diff.added_texts == ["C"]
    assert diff.removed_texts == ["A"]
    assert diff.element_count_delta == 0


def test_verifier_reports_no_change():
    action = AgentAction(action=ActionType.CLICK, x=10, y=10)
    verification = Verifier().verify(make_state(), make_state(), action, ok_result(action))

    assert verification.status == "no_change"
    assert verification.success is False


def test_verifier_reports_page_transition():
    action = AgentAction(action=ActionType.CLICK, x=10, y=10)
    verification = Verifier().verify(
        make_state(screen_id="screen_1"),
        make_state(screen_id="screen_2"),
        action,
        ok_result(action),
    )

    assert verification.status == "page_transition"
    assert verification.success is True


def test_verifier_reports_input_success():
    action = AgentAction(action=ActionType.INPUT, text="coffee")
    verification = Verifier().verify(
        make_state(texts=["Search"]),
        make_state(texts=["Search", "coffee"]),
        action,
        ok_result(action),
    )

    assert verification.status == "input_success"
    assert verification.success is True


def test_verifier_rejects_search_input_when_text_is_not_visible():
    action = AgentAction(action=ActionType.INPUT, text="虎牙微凉", reason="search query")
    verification = Verifier().verify(
        make_state(texts=["Search"]),
        make_state(screen_id="screen_2", texts=["Search", "推荐"]),
        action,
        ok_result(action),
    )

    assert verification.status == "input_text_missing"
    assert verification.success is False


def test_verifier_reports_no_results_even_after_input():
    action = AgentAction(action=ActionType.INPUT, text="周杰伦")
    verification = Verifier().verify(
        make_state(texts=["Search"]),
        make_state(screen_id="screen_2", texts=["周杰伦", "没有搜到相关歌曲"]),
        action,
        ok_result(action),
    )

    assert verification.status == "no_results"
    assert verification.success is False


def test_verifier_reports_search_not_submitted_when_suggestions_remain():
    action = AgentAction(action=ActionType.SUBMIT, target_id="e1")
    before = UIState(
        screen_id="before",
        elements=[
            UIElement(id="e1", text="虎牙微凉", role="input_box", bbox=[0, 0, 100, 40], clickable=True, editable=True),
            UIElement(id="e2", text="历史搜索", role="text", bbox=[0, 50, 100, 80]),
        ],
    )
    after = UIState(
        screen_id="after",
        elements=[
            UIElement(id="e1", text="虎牙微凉", role="input_box", bbox=[0, 0, 100, 40], clickable=True, editable=True),
            UIElement(id="e2", text="历史搜索", role="text", bbox=[0, 50, 100, 80]),
            UIElement(id="e3", text="猜你想搜", role="text", bbox=[0, 90, 100, 120]),
        ],
    )

    verification = Verifier().verify(before, after, action, ok_result(action))

    assert verification.status == "search_not_submitted"
    assert verification.success is False


def test_verifier_reports_search_not_submitted_when_keyboard_search_surface_remains():
    action = AgentAction(action=ActionType.SUBMIT, target_id="e1")
    before = UIState(
        screen_id="before",
        elements=[
            UIElement(id="e1", text="搜索, Agent", role="input_box", bbox=[133, 52, 1749, 108], clickable=True, editable=True),
            UIElement(id="e2", text="搜索", role="button", bbox=[1840, 42, 1892, 119], clickable=True),
            UIElement(id="e3", text="Search", role="text_button", bbox=[1041, 1049, 1361, 1116], clickable=True, source=["ocr"]),
            UIElement(id="e4", text="Clear", role="virtual_text", bbox=[663, 1073, 721, 1092], source=["ocr"]),
            UIElement(id="e5", text="Text", role="virtual_text", bbox=[727, 1074, 776, 1092], source=["ocr"]),
            UIElement(id="e6", text="Switch", role="virtual_text", bbox=[1622, 1073, 1695, 1092], source=["ocr"]),
            UIElement(id="e7", text="IME", role="virtual_text", bbox=[1704, 1074, 1745, 1092], source=["ocr"]),
        ],
    )
    after = UIState(
        screen_id="after",
        elements=before.elements,
    )

    verification = Verifier().verify(before, after, action, ok_result(action))

    assert verification.status == "search_not_submitted"
    assert verification.success is False


def test_verifier_reports_popup_blocked():
    action = AgentAction(action=ActionType.CLICK, x=10, y=10)
    after = make_state(screen_id="screen_2", has_popup=True)
    after.page_semantics["dismiss_target_id"] = "e1"
    verification = Verifier().verify(
        make_state(has_popup=False),
        after,
        action,
        ok_result(action),
    )

    assert verification.status == "popup_blocked"
    assert verification.success is False


def test_verifier_does_not_report_popup_blocked_for_nonblocking_ad_text():
    action = AgentAction(action=ActionType.CLICK, x=10, y=10)
    before = make_state(has_popup=False)
    after = make_state(
        screen_id="screen_2",
        texts=["首页", "广告", "推荐"],
        has_popup=True,
    )

    verification = Verifier().verify(before, after, action, ok_result(action))

    assert verification.status == "page_transition"
    assert verification.success is True
