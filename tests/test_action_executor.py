from mobile_agent.core.exceptions import ActionValidationError
from mobile_agent.core.schema import UIElement, UIState
from mobile_agent.execution.action_executor import ActionExecutor
from mobile_agent.execution.action_validator import ActionValidator


class FakeADB:
    def __init__(self):
        self.calls = []

    def tap(self, x, y):
        self.calls.append(("tap", x, y))

    def input_text(self, text):
        self.calls.append(("input_text", text))

    def press_enter(self):
        self.calls.append(("press_enter",))

    def press_search(self):
        self.calls.append(("press_search",))
        return "fake search"

    def swipe(self, x1, y1, x2, y2, duration_ms=300):
        self.calls.append(("swipe", x1, y1, x2, y2, duration_ms))

    def back(self):
        self.calls.append(("back",))

    def home(self):
        self.calls.append(("home",))


def sample_state():
    return UIState(
        screen_id="screen_test",
        elements=[
            UIElement(
                id="e1",
                text="Search",
                role="input_box",
                bbox=[10, 20, 110, 220],
                clickable=True,
                editable=True,
                source=["accessibility"],
            )
        ],
    )


def test_validator_resolves_target_id_to_center_point():
    resolved = ActionValidator().parse_and_validate({"action": "click", "target_id": "e1"}, sample_state())

    assert resolved.x == 60
    assert resolved.y == 120
    assert resolved.target.text == "Search"


def test_validator_rejects_click_without_coordinates_or_target():
    try:
        ActionValidator().parse_and_validate({"action": "click"})
    except ActionValidationError as exc:
        assert "requires x/y" in str(exc)
    else:
        raise AssertionError("Expected ActionValidationError")


def test_executor_clicks_coordinate_action():
    adb = FakeADB()
    result = ActionExecutor(adb).execute({"action": "click", "x": 12, "y": 34})

    assert result.success is True
    assert result.executed is True
    assert adb.calls == [("tap", 12, 34)]


def test_executor_inputs_after_focusing_target():
    adb = FakeADB()
    result = ActionExecutor(adb).execute({"action": "input", "target_id": "e1", "text": "hello"}, sample_state())

    assert result.success is True
    assert adb.calls == [("tap", 60, 120), ("input_text", "hello")]


def test_executor_submits_after_focusing_target():
    adb = FakeADB()
    result = ActionExecutor(adb).execute({"action": "submit", "target_id": "e1"}, sample_state())

    assert result.success is True
    assert adb.calls == [("tap", 60, 120), ("press_search",)]


def test_executor_supports_swipe_back_home_wait_and_done():
    adb = FakeADB()
    executor = ActionExecutor(adb)

    swipe = executor.execute({"action": "swipe", "direction": "up", "duration_ms": 250})
    back = executor.execute({"action": "back"})
    home = executor.execute({"action": "home"})
    wait = executor.execute({"action": "wait", "duration_ms": 0})
    done = executor.execute({"action": "done", "reason": "finished"})

    assert swipe.success is True
    assert back.success is True
    assert home.success is True
    assert wait.success is True
    assert done.success is True
    assert done.executed is False
    assert adb.calls == [
        ("swipe", 540, 1500, 540, 500, 250),
        ("back",),
        ("home",),
    ]
