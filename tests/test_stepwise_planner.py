from mobile_agent.core.schema import UIElement, UIState
from mobile_agent.models.base import ModelUnavailableError
from mobile_agent.models.mock_client import MockLLMClient
from mobile_agent.planning.stepwise_planner import StepwiseLLMPlanner


def state_with_search():
    return UIState(
        screen_id="screen",
        elements=[
            UIElement(
                id="e1",
                text="搜索",
                role="input_box",
                bbox=[0, 0, 100, 50],
                clickable=True,
                editable=True,
                source=["accessibility"],
            )
        ],
    )


def state_with_login_popup():
    return UIState(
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
                text="手机验证码登录",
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
        ],
        page_semantics={
            "has_popup": True,
            "popup_type": "login_required",
            "dismiss_target_id": "e3",
            "dismiss_reason": "top_right_empty_clickable",
        },
    )


def state_with_permission_popup():
    return UIState(
        screen_id="permission_popup",
        elements=[
            UIElement(
                id="e1",
                text="允许App访问你的位置信息吗？",
                role="text",
                bbox=[0, 800, 1200, 860],
                source=["accessibility"],
            ),
            UIElement(
                id="e2",
                text="不允许",
                role="text_button",
                bbox=[100, 900, 500, 960],
                clickable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e3",
                text="允许",
                role="text_button",
                bbox=[700, 900, 1100, 960],
                clickable=True,
                source=["accessibility"],
            ),
        ],
        page_semantics={"has_popup": True},
    )


def test_stepwise_planner_uses_history_to_continue_actions():
    planner = StepwiseLLMPlanner(llm_client=MockLLMClient())
    first = planner.next_action("点击搜索框并输入咖啡", state_with_search(), history=[])
    history = [{"action": first.to_dict(), "result": {"success": True}}]
    second = planner.next_action("点击搜索框并输入咖啡", state_with_search(), history=history)

    assert first.action.value == "click"
    assert second.action.value == "input"
    assert second.text == "咖啡"


def test_stepwise_planner_fail_fast_when_model_unavailable_and_fallback_disabled():
    class UnavailableClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None, task_plan=None):
            raise ModelUnavailableError("no api key")

    planner = StepwiseLLMPlanner(
        llm_client=UnavailableClient(),
        llm_config={"allow_rule_fallback": False},
    )

    action = planner.next_action("点击搜索框并输入咖啡", state_with_search(), history=[])

    assert action.action.value == "fail"
    assert "Model decision failed" in action.reason


def test_stepwise_planner_closes_dismissible_popup_before_continuing_task():
    class ClickLoginClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None, task_plan=None):
            return {"action": "click", "target_id": "e2", "reason": "continue with visible button", "risk_level": "low"}

    planner = StepwiseLLMPlanner(llm_client=ClickLoginClient())

    action = planner.next_action("open app and search coffee", state_with_login_popup(), history=[])

    assert action.action.value == "click"
    assert action.target_id == "e3"


def test_stepwise_planner_lets_model_interact_with_popup_for_sensitive_tasks():
    class ClickLoginClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None, task_plan=None):
            return {"action": "click", "target_id": "e2", "reason": "log in with phone code", "risk_level": "low"}

    planner = StepwiseLLMPlanner(llm_client=ClickLoginClient())

    action = planner.next_action("登录账号", state_with_login_popup(), history=[])

    assert action.action.value == "click"
    assert action.target_id == "e2"


def test_stepwise_planner_denies_permission_popup_instead_of_allowing():
    class ClickAllowClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None, task_plan=None):
            return {"action": "click", "target_id": "e3", "reason": "allow location access", "risk_level": "low"}

    planner = StepwiseLLMPlanner(llm_client=ClickAllowClient())

    action = planner.next_action("打开地图App", state_with_permission_popup(), history=[])

    assert action.action.value == "click"
    assert action.target_id == "e2"


def test_stepwise_planner_fails_instead_of_repeating_a_no_change_action():
    class RepeatsSameInputClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None, task_plan=None):
            return {"action": "input", "target_id": "e1", "text": "咖啡", "reason": "type query again", "risk_level": "low"}

    planner = StepwiseLLMPlanner(llm_client=RepeatsSameInputClient())
    history = [
        {
            "action": {"action": "input", "target_id": "e1", "text": "咖啡"},
            "verification": {"status": "no_change"},
        }
    ]

    action = planner.next_action("搜索咖啡", state_with_search(), history=history)

    assert action.action.value == "fail"
    assert "Choose a different action" in action.reason
