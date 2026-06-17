from mobile_agent.agent.runner import StepwiseAgentRunner
from mobile_agent.core.schema import ActionType, AgentAction, UIElement, UIState, VerificationResult
from mobile_agent.verification.task_success import TaskSuccessChecker


def launcher_state():
    return UIState(
        screen_id="launcher",
        app_package="com.android.launcher3",
        elements=[
            UIElement(id="e1", text="虎牙直播", role="text_button", bbox=[0, 0, 100, 100], clickable=True),
        ],
    )


def test_runner_reobserves_after_launcher_app_click_no_change():
    action = AgentAction(action=ActionType.CLICK, target_id="e1")
    verification = VerificationResult(status="no_change", success=False, reason="unchanged")

    assert StepwiseAgentRunner._should_reobserve_after_launch_click(None, launcher_state(), action, verification) is True


def test_runner_does_not_reobserve_non_launcher_no_change():
    state = launcher_state()
    state.app_package = "com.huya.live"
    action = AgentAction(action=ActionType.CLICK, target_id="e1")
    verification = VerificationResult(status="no_change", success=False, reason="unchanged")

    assert StepwiseAgentRunner._should_reobserve_after_launch_click(None, state, action, verification) is False


def test_runner_stops_on_non_recoverable_failure():
    result = {"success": False, "status": "safety_blocked"}
    verification = {"status": "safety_blocked"}
    reflection = {"should_retry": False, "recovery_action": None}

    assert StepwiseAgentRunner._terminal_failure_status(None, result, verification, reflection) == "safety_blocked"


def test_runner_keeps_recoverable_failure_in_loop():
    result = {"success": False, "status": "executed"}
    verification = {"status": "popup_blocked"}
    reflection = {"should_retry": True, "recovery_action": {"action": "back"}}

    assert StepwiseAgentRunner._terminal_failure_status(None, result, verification, reflection) is None


def test_runner_detects_repeated_click_location():
    history = [
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}}
        for _ in range(5)
    ]

    assert StepwiseAgentRunner._should_abort_for_repeated_click(None, history) is True


def test_runner_does_not_abort_before_five_repeats():
    history = [
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}}
        for _ in range(4)
    ]

    assert StepwiseAgentRunner._should_abort_for_repeated_click(None, history) is False


def test_runner_allows_different_click_locations():
    history = [
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}},
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (420, 180)"}},
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}},
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}},
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}},
    ]

    assert StepwiseAgentRunner._should_abort_for_repeated_click(None, history) is False


def test_task_success_checker_rejects_done_like_state_without_verified_search_flow():
    ok, reason = TaskSuccessChecker().is_complete(
        "\u6253\u5f00\u864e\u7259APP,\u641c\u7d22\u864e\u7259\u5fae\u51c9\u5e76\u70b9\u51fb\u7b2c\u4e00\u4e2a\u5185\u5bb9",
        UIState(
            screen_id="wrong_detail",
            page_semantics={"page_type": "content_detail"},
            elements=[UIElement(id="e1", text="\u864e\u7259 | \u95ee\u9053", role="text")],
        ),
        history=[],
        last_action=None,
    )

    assert ok is False
    assert "Search text has not been input successfully" in reason
