from mobile_agent.core.schema import ActionType, AgentAction, ExecutionResult, UIElement, UIState


def test_action_to_dict_uses_protocol_values():
    action = AgentAction(action=ActionType.CLICK, target_id="e1", reason="open search")

    data = action.to_dict()

    assert data["action"] == "click"
    assert data["target_id"] == "e1"
    assert data["risk_level"] == "low"


def test_action_from_dict_parses_protocol_values():
    action = AgentAction.from_dict({"action": "wait", "duration_ms": 1000, "risk_level": "medium"})

    assert action.action == ActionType.WAIT
    assert action.duration_ms == 1000
    assert action.risk_level.value == "medium"


def test_ui_state_serializes_elements():
    state = UIState(
        screen_id="screen_001",
        elements=[UIElement(id="e1", text="Search", role="input_box", bbox=[1, 2, 3, 4])],
    )

    data = state.to_dict()

    assert data["screen_id"] == "screen_001"
    assert data["elements"][0]["text"] == "Search"


def test_execution_result_serializes_nested_action():
    action = AgentAction(action=ActionType.DONE, reason="finished")
    result = ExecutionResult(True, action, "done")

    data = result.to_dict()

    assert data["action"]["action"] == "done"
    assert data["success"] is True
