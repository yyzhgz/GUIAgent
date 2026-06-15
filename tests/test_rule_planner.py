from mobile_agent.core.schema import ActionType, UIElement, UIState
from mobile_agent.grounding.rule_grounder import RuleGrounder
from mobile_agent.planning.task_planner import RuleBasedPlanner


def sample_state():
    return UIState(
        screen_id="screen_search",
        elements=[
            UIElement(
                id="e1",
                text="搜索",
                role="input_box",
                bbox=[20, 40, 600, 120],
                clickable=True,
                editable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e2",
                text="提交",
                role="button",
                bbox=[700, 40, 900, 120],
                clickable=True,
                source=["accessibility"],
            ),
        ],
    )


def test_rule_grounder_finds_search_box():
    element = RuleGrounder().find_search_box(sample_state())

    assert element is not None
    assert element.id == "e1"


def test_rule_based_planner_clicks_and_inputs_chinese_query():
    actions = RuleBasedPlanner().plan("点击搜索框并输入咖啡", sample_state())

    assert [action.action for action in actions] == [ActionType.CLICK, ActionType.INPUT, ActionType.DONE]
    assert actions[0].target_id == "e1"
    assert actions[1].target_id == "e1"
    assert actions[1].text == "咖啡"


def test_rule_based_planner_submits_when_task_asks():
    actions = RuleBasedPlanner().plan("点击搜索框并输入咖啡然后提交", sample_state())

    assert [action.action for action in actions] == [
        ActionType.CLICK,
        ActionType.INPUT,
        ActionType.CLICK,
        ActionType.DONE,
    ]
    assert actions[2].target_id == "e2"


def test_rule_based_planner_supports_back_task():
    actions = RuleBasedPlanner().plan("返回上一页", sample_state())

    assert [action.action for action in actions] == [ActionType.BACK, ActionType.DONE]


def test_rule_based_planner_fails_when_search_box_missing():
    state = UIState(screen_id="empty", elements=[])
    actions = RuleBasedPlanner().plan("点击搜索框并输入咖啡", state)

    assert len(actions) == 1
    assert actions[0].action == ActionType.FAIL


def test_rule_based_planner_uses_top_home_search_entry_before_content():
    state = UIState(
        screen_id="home",
        elements=[
            UIElement(id="e1", text="", role="clickable", bbox=[0, 52, 955, 108], clickable=True, source=["accessibility"]),
            UIElement(id="e2", text="推荐", role="text", bbox=[120, 135, 182, 180], source=["accessibility"]),
            UIElement(id="e3", text="首页", role="text", bbox=[102, 1844, 138, 1871], source=["accessibility"]),
            UIElement(id="e4", text="童可可【好运】", role="clickable", bbox=[8, 641, 596, 1069], clickable=True, source=["accessibility"]),
        ],
    )

    actions = RuleBasedPlanner().plan("打开虎牙App,搜索虎牙微凉，点开第一个内容", state)

    assert actions[0].action == ActionType.CLICK
    assert actions[0].target_id == "e1"
