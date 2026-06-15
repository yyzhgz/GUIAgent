from pathlib import Path
from uuid import uuid4

from mobile_agent.core.schema import UIElement, UIState
from mobile_agent.exploration.explorer import Explorer
from mobile_agent.memory.app_memory_store import AppMemoryStore
from mobile_agent.planning.task_planner import RuleBasedPlanner


def make_state(has_popup=False):
    return UIState(
        screen_id="screen_home",
        app_package="com.example",
        elements=[
            UIElement(
                id="e1",
                text="搜索",
                role="text_button",
                bbox=[10, 20, 300, 80],
                clickable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e2",
                text="首页",
                role="tab",
                bbox=[0, 900, 200, 1000],
                clickable=True,
                source=["accessibility"],
            ),
            UIElement(
                id="e3",
                text="取消",
                role="button",
                bbox=[300, 500, 500, 580],
                clickable=True,
                source=["accessibility"],
            ),
        ],
        page_semantics={"has_popup": has_popup},
    )


def test_explorer_extracts_search_tabs_and_popups():
    memory = Explorer().explore(make_state(has_popup=True))

    assert memory["app_package"] == "com.example"
    assert memory["home"]["search_entries"][0]["id"] == "e1"
    assert memory["home"]["tabs"][0]["id"] == "e2"
    assert memory["home"]["popup_controls"][0]["id"] == "e3"


def test_app_memory_store_round_trips_json():
    path = Path("runs") / f"test_app_memory_{uuid4().hex}" / "app_memory.json"
    store = AppMemoryStore(path)
    memory = Explorer().explore(make_state())

    store.save(memory)
    loaded = store.load()

    assert loaded["screen_id"] == "screen_home"
    assert loaded["home"]["search_entries"][0]["text"] == "搜索"


def test_planner_uses_app_memory_search_entry():
    memory = {
        "home": {
            "search_entries": [
                {
                    "id": "e1",
                    "text": "搜索",
                }
            ]
        }
    }

    actions = RuleBasedPlanner(app_memory=memory).plan("点击搜索框并输入咖啡", make_state())

    assert actions[0].target_id == "e1"

