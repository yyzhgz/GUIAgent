from mobile_agent.agent.runner import StepwiseAgentRunner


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
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}},
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}},
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}},
    ]

    assert StepwiseAgentRunner._should_abort_for_repeated_click(None, history) is True


def test_runner_allows_different_click_locations():
    history = [
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}},
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (420, 180)"}},
        {"action": {"action": "click"}, "result": {"executed": True, "message": "clicked at (350, 96)"}},
    ]

    assert StepwiseAgentRunner._should_abort_for_repeated_click(None, history) is False
