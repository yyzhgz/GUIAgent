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


def test_verifier_reports_popup_blocked():
    action = AgentAction(action=ActionType.CLICK, x=10, y=10)
    verification = Verifier().verify(
        make_state(has_popup=False),
        make_state(screen_id="screen_2", has_popup=True),
        action,
        ok_result(action),
    )

    assert verification.status == "popup_blocked"
    assert verification.success is False
