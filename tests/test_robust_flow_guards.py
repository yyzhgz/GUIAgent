from mobile_agent.core.schema import ActionType, AgentAction, ExecutionResult, UIElement, UIState
from mobile_agent.planning.stepwise_planner import StepwiseLLMPlanner
from mobile_agent.planning.task_planner import RuleBasedPlanner
from mobile_agent.verification.verifier import Verifier


def test_rule_based_planner_opens_app_from_launcher_before_searching():
    state = UIState(
        screen_id="launcher",
        app_package="com.android.launcher3",
        elements=[
            UIElement(
                id="e1",
                text="Huya Live",
                role="text_button",
                bbox=[15, 58, 210, 386],
                clickable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e2",
                text="Zotero Beta",
                role="text_button",
                bbox=[795, 58, 990, 386],
                clickable=True,
                source=["accessibility"],
            ),
        ],
    )

    actions = RuleBasedPlanner().plan("open Huya app and search coffee", state)

    assert len(actions) == 1
    assert actions[0].action == ActionType.CLICK
    assert actions[0].target_id == "e1"


def test_stepwise_planner_denies_optional_permission_popup():
    class AllowTooRiskyClient:
        def decide_next_action(self, task, ui_state, history, app_memory=None, task_plan=None):
            return {"action": "click", "target_id": "e2", "reason": "allow permission", "risk_level": "low"}

    state = UIState(
        screen_id="permission",
        page_semantics={"has_popup": True},
        elements=[
            UIElement(id="e1", text="Allow app to access device logs?", role="text", bbox=[0, 0, 500, 100]),
            UIElement(id="e2", text="Allow once", role="button", bbox=[0, 120, 500, 200], clickable=True),
            UIElement(id="e3", text="Deny", role="button", bbox=[0, 220, 500, 300], clickable=True),
        ],
    )

    action = StepwiseLLMPlanner(llm_client=AllowTooRiskyClient()).next_action("open Huya app", state, history=[])

    assert action.action == ActionType.CLICK
    assert action.target_id == "e3"


def test_stepwise_planner_falls_back_when_model_action_is_invalid():
    class InvalidActionClient:
        def decide_next_action(self, task, ui_state, history, app_memory=None, task_plan=None):
            return {"action": "teleport", "reason": "bad model output"}

    state = UIState(
        screen_id="search",
        elements=[
            UIElement(
                id="e1",
                text="搜索",
                role="input_box",
                bbox=[0, 0, 500, 80],
                clickable=True,
                editable=True,
                source=["accessibility"],
            )
        ],
    )

    action = StepwiseLLMPlanner(llm_client=InvalidActionClient()).next_action("搜索咖啡", state, history=[])

    assert action.action == ActionType.CLICK
    assert action.target_id == "e1"


def test_verifier_preserves_safety_blocked_status_without_after_state():
    state = UIState(screen_id="risk")
    action = AgentAction(action=ActionType.CLICK, target_id="e1")
    execution = ExecutionResult(False, action, "safety_blocked", "blocked", executed=False)

    verification = Verifier().verify(state, None, action, execution)

    assert verification.status == "safety_blocked"
    assert verification.reason == "blocked"
