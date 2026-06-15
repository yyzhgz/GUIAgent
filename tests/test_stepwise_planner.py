from mobile_agent.core.schema import UIElement, UIState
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


def state_with_content_cards():
    return UIState(
        screen_id="results",
        elements=[
            UIElement(
                id="e1",
                text="虎牙小锦儿",
                role="input_box",
                bbox=[98, 58, 1158, 114],
                clickable=True,
                editable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e2",
                text="虎牙小锦儿",
                role="text_button",
                bbox=[28, 196, 181, 249],
                clickable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e3",
                text="CardItem-内容",
                role="clickable",
                bbox=[0, 837, 1200, 1878],
                clickable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e4",
                text="卡片-内容-视频",
                role="clickable",
                bbox=[29, 1021, 1171, 1665],
                clickable=True,
                source=["accessibility"],
            ),
        ],
    )


def state_with_home_feed_and_search_entry():
    return UIState(
        screen_id="home",
        elements=[
            UIElement(
                id="e1",
                text="",
                role="clickable",
                bbox=[0, 52, 955, 108],
                clickable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e2",
                text="推荐",
                role="text",
                bbox=[120, 135, 182, 180],
                source=["accessibility"],
            ),
            UIElement(
                id="e3",
                text="首页",
                role="text",
                bbox=[102, 1844, 138, 1871],
                source=["accessibility"],
            ),
            UIElement(
                id="e4",
                text="童可可【好运】",
                role="clickable",
                bbox=[8, 641, 596, 1069],
                clickable=True,
                source=["accessibility"],
            ),
        ],
    )


def state_with_pending_search_and_cards():
    return UIState(
        screen_id="pending_search",
        elements=[
            UIElement(
                id="e1",
                text="coffee",
                role="input_box",
                bbox=[98, 58, 1158, 114],
                clickable=True,
                editable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e2",
                text="history",
                role="text",
                bbox=[28, 139, 1137, 176],
                clickable=False,
                source=["accessibility"],
            ),
            UIElement(
                id="e3",
                text="coffee",
                role="text_button",
                bbox=[28, 196, 156, 249],
                clickable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e4",
                text="CardItem-content",
                role="clickable",
                bbox=[0, 851, 1200, 1858],
                clickable=True,
                source=["accessibility"],
            ),
        ],
    )


def test_stepwise_planner_uses_history_to_continue_actions():
    planner = StepwiseLLMPlanner(llm_client=MockLLMClient())
    first = planner.next_action("点击搜索框并输入咖啡", state_with_search(), history=[])
    history = [{"action": first.to_dict(), "result": {"success": True}}]
    second = planner.next_action("点击搜索框并输入咖啡", state_with_search(), history=history)

    assert first.action.value == "click"
    assert second.action.value == "input"
    assert second.text == "咖啡"


def test_stepwise_planner_guards_direct_search_query_after_click():
    class DoneTooEarlyClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None):
            if history:
                return {"action": "done", "reason": "too early", "risk_level": "low"}
            return {"action": "click", "target_id": "e1", "reason": "open search", "risk_level": "low"}

    planner = StepwiseLLMPlanner(llm_client=DoneTooEarlyClient())
    first = planner.next_action("搜索周杰伦", state_with_search(), history=[])
    second = planner.next_action("搜索周杰伦", state_with_search(), history=[{"action": first.to_dict()}])

    assert first.action.value == "click"
    assert second.action.value == "input"
    assert second.text == "周杰伦"


def test_stepwise_planner_stops_repeated_no_change_action_when_no_alternative():
    planner = StepwiseLLMPlanner(llm_client=MockLLMClient())
    action = planner.next_action(
        "搜索周杰伦",
        state_with_search(),
        history=[
            {
                "action": {"action": "input", "target_id": "e1", "text": "周杰伦"},
                "verification": {"status": "no_change"},
            }
        ],
    )

    assert action.action.value == "fail"


def test_stepwise_planner_does_not_done_before_opening_first_content():
    class DoneAfterInputClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None):
            return {"action": "done", "reason": "typed query", "risk_level": "low"}

    planner = StepwiseLLMPlanner(llm_client=DoneAfterInputClient())
    history = [
        {
            "action": {"action": "input", "text": "虎牙小锦儿"},
            "verification": {"status": "input_success", "success": True},
        }
    ]
    action = planner.next_action("搜索虎牙小锦儿，并点开第一个内容", state_with_content_cards(), history=history)

    assert action.action.value == "click"
    assert action.target_id == "e3"


def test_stepwise_planner_does_not_click_feed_content_before_searching():
    class ClickFeedClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None):
            return {"action": "click", "target_id": "e4", "reason": "open first visible content", "risk_level": "low"}

    planner = StepwiseLLMPlanner(llm_client=ClickFeedClient())

    action = planner.next_action("打开虎牙App,搜索虎牙微凉，点开第一个内容", state_with_home_feed_and_search_entry(), history=[])

    assert action.action.value == "click"
    assert action.target_id == "e1"


def test_stepwise_planner_extracts_query_without_followup_instruction():
    planner = StepwiseLLMPlanner(llm_client=MockLLMClient())
    first = planner.next_action("打开虎牙App,搜索虎牙微凉，点开第一个内容", state_with_home_feed_and_search_entry(), history=[])
    history = [
        {
            "action": first.to_dict(),
            "result": {"success": True, "message": "clicked at (477, 80)"},
            "verification": {"status": "no_change", "success": False},
        }
    ]

    action = planner.next_action("打开虎牙App,搜索虎牙微凉，点开第一个内容", state_with_home_feed_and_search_entry(), history=history)

    assert action.action.value == "input"
    assert action.text == "虎牙微凉"


def test_stepwise_planner_rejects_done_without_content_click_after_search():
    class DoneClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None):
            return {"action": "done", "reason": "looks like detail", "risk_level": "low"}

    planner = StepwiseLLMPlanner(llm_client=DoneClient())
    history = [
        {
            "action": {"action": "input", "text": "虎牙微凉"},
            "verification": {"status": "input_success", "success": True},
        }
    ]

    action = planner.next_action("搜索虎牙微凉，点开第一个内容", state_with_content_cards(), history=history)

    assert action.action.value == "click"
    assert action.target_id == "e3"


def test_stepwise_planner_tries_alternate_content_after_no_change():
    class RepeatBadTargetClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None):
            return {"action": "click", "target_id": "e2", "reason": "bad history chip", "risk_level": "low"}

    planner = StepwiseLLMPlanner(llm_client=RepeatBadTargetClient())
    history = [
        {
            "action": {"action": "input", "text": "虎牙小锦儿"},
            "verification": {"status": "input_success", "success": True},
        },
        {
            "action": {"action": "click", "target_id": "e2"},
            "verification": {"status": "no_change", "success": False},
        },
    ]
    action = planner.next_action("搜索虎牙小锦儿，并点开第一个内容", state_with_content_cards(), history=history)

    assert action.action.value == "click"
    assert action.target_id == "e3"


def test_stepwise_planner_submits_pending_search_before_clicking_content():
    class ClickHistoryClient(MockLLMClient):
        def decide_next_action(self, task, ui_state, history, app_memory=None):
            return {"action": "click", "target_id": "e3", "reason": "click history", "risk_level": "low"}

    planner = StepwiseLLMPlanner(llm_client=ClickHistoryClient())
    history = [
        {
            "action": {"action": "input", "text": "coffee"},
            "verification": {"status": "input_success", "success": True},
        }
    ]

    action = planner.next_action("search coffee and open first content", state_with_pending_search_and_cards(), history=history)

    assert action.action.value == "submit"
    assert action.target_id == "e1"
