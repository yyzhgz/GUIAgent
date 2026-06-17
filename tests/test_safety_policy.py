from mobile_agent.core.schema import ActionType, AgentAction, UIElement, UIState
from mobile_agent.execution.action_executor import ActionExecutor
from mobile_agent.safety.risk_detector import RiskDetector
from mobile_agent.safety.safety_policy import SafetyPolicy


class FakeADB:
    def __init__(self):
        self.calls = []

    def tap(self, x, y):
        self.calls.append(("tap", x, y))

    def input_text(self, text):
        self.calls.append(("input_text", text))


def risky_state():
    return UIState(
        screen_id="risk",
        elements=[
            UIElement(
                id="e1",
                text="确认支付",
                role="button",
                bbox=[10, 20, 210, 100],
                clickable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e2",
                text="普通按钮",
                role="button",
                bbox=[10, 140, 210, 220],
                clickable=True,
                source=["accessibility"],
            ),
        ],
    )


def test_risk_detector_blocks_payment_target():
    action = AgentAction(action=ActionType.CLICK, target_id="e1")
    target = risky_state().elements[0]

    risk = RiskDetector().assess(action, ui_state=risky_state(), target=target)

    assert risk.blocked is True
    assert risk.risk_level == "high"
    assert "支付" in risk.matched_keywords


def test_action_executor_does_not_click_high_risk_button():
    adb = FakeADB()
    action = {"action": "click", "target_id": "e1", "reason": "confirm"}

    result = ActionExecutor(adb).execute(action, risky_state())

    assert result.success is False
    assert result.status == "safety_blocked"
    assert result.executed is False
    assert adb.calls == []


def test_action_executor_allows_low_risk_button():
    adb = FakeADB()
    action = {"action": "click", "target_id": "e2", "reason": "open"}

    result = ActionExecutor(adb).execute(action, risky_state())

    assert result.success is True
    assert result.status == "executed"
    assert adb.calls == [("tap", 110, 180)]


def test_action_executor_blocks_sensitive_input_text():
    adb = FakeADB()
    state = UIState(
        screen_id="login",
        elements=[
            UIElement(
                id="e1",
                text="输入框",
                role="input_box",
                bbox=[0, 0, 100, 80],
                clickable=True,
                editable=True,
                source=["accessibility"],
            )
        ],
    )

    result = ActionExecutor(adb).execute({"action": "input", "target_id": "e1", "text": "密码123"}, state)

    assert result.status == "safety_blocked"
    assert adb.calls == []


def test_safety_policy_allows_known_popup_dismiss_target_on_risky_page():
    state = UIState(
        screen_id="login_popup",
        elements=[
            UIElement(
                id="e1",
                text="登录后才能继续操作",
                role="text",
                bbox=[0, 1491, 1200, 1528],
                source=["accessibility"],
            ),
            UIElement(
                id="e2",
                text="",
                role="image",
                bbox=[1116, 1439, 1200, 1523],
                clickable=True,
                source=["accessibility"],
            ),
        ],
        page_semantics={"has_popup": True, "dismiss_target_id": "e2"},
    )
    action = AgentAction(action=ActionType.CLICK, target_id="e2", reason="close popup")

    risk = SafetyPolicy().check(action, ui_state=state, target=state.elements[1])

    assert risk.blocked is False
    assert risk.risk_level == "low"
