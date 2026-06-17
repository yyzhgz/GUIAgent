import json

from PIL import Image

from mobile_agent.core.schema import UIElement, UIState
from mobile_agent.grounding.vlm_grounder import VLMGrounder
from mobile_agent.models.base import ModelUnavailableError
from mobile_agent.models.qwen_vl_client import QwenVLClient
from mobile_agent.planning.stepwise_planner import StepwiseLLMPlanner


def make_screenshot(tmp_path):
    path = tmp_path / "screen.png"
    Image.new("RGB", (200, 200), color="white").save(path)
    return str(path)


def state_with_icon_buttons(screenshot_path):
    return UIState(
        screen_id="icons",
        screenshot_path=screenshot_path,
        elements=[
            UIElement(id="e1", text="", role="image", bbox=[0, 0, 50, 50], clickable=True, source=["accessibility"]),
            UIElement(id="e2", text="", role="image", bbox=[60, 0, 110, 50], clickable=True, source=["accessibility"]),
            UIElement(id="e3", text="", role="image", bbox=[120, 0, 170, 50], clickable=True, source=["accessibility"]),
        ],
    )


class FakeVLMClient:
    def __init__(self, mark=None, available=True):
        self.mark = mark
        self.available = available
        self.calls = []

    def is_available(self):
        return self.available

    def ground(self, task, screenshot_path, ui_state=None, app_memory=None):
        self.calls.append((task, screenshot_path))
        return {"mark": self.mark, "reason": "stub"}


def test_qwen_vl_client_unavailable_without_api_key(monkeypatch):
    monkeypatch.delenv("QWEN_API_KEY", raising=False)
    assert QwenVLClient(api_key=None).is_available() is False


def test_qwen_vl_client_sends_image_and_parses_mark(monkeypatch, tmp_path):
    screenshot_path = make_screenshot(tmp_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return b'{"choices":[{"message":{"content":"{\\"mark\\":2,\\"reason\\":\\"ok\\"}"}}]}'

    captured = {}

    def fake_urlopen(request, timeout):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr("mobile_agent.models.qwen_vl_client.urllib.request.urlopen", fake_urlopen)

    client = QwenVLClient(api_key="sk-test")
    result = client.ground("click the search icon", screenshot_path)

    assert result == {"mark": 2, "reason": "ok"}
    image_url = captured["body"]["messages"][1]["content"][0]["image_url"]["url"]
    assert image_url.startswith("data:image/png;base64,")


def test_qwen_vl_client_raises_when_unavailable(tmp_path):
    client = QwenVLClient(api_key=None)
    try:
        client.ground("click something", make_screenshot(tmp_path))
        assert False, "expected ModelUnavailableError"
    except ModelUnavailableError:
        pass


def test_vlm_grounder_returns_element_for_selected_mark(tmp_path):
    screenshot_path = make_screenshot(tmp_path)
    state = state_with_icon_buttons(screenshot_path)
    fake_client = FakeVLMClient(mark=2)
    grounder = VLMGrounder(vlm_client=fake_client)

    element = grounder.ground("click the middle icon", state)

    assert element is not None
    assert element.id == "e2"
    assert fake_client.calls and fake_client.calls[0][0] == "click the middle icon"


def test_vlm_grounder_returns_none_when_client_unavailable(tmp_path):
    screenshot_path = make_screenshot(tmp_path)
    state = state_with_icon_buttons(screenshot_path)
    grounder = VLMGrounder(vlm_client=FakeVLMClient(mark=1, available=False))

    assert grounder.ground("click something", state) is None


def test_vlm_grounder_returns_none_without_screenshot():
    state = UIState(
        screen_id="no_screenshot",
        elements=[UIElement(id="e1", text="", role="image", bbox=[0, 0, 10, 10], clickable=True, source=["accessibility"])],
    )
    grounder = VLMGrounder(vlm_client=FakeVLMClient(mark=1))

    assert grounder.ground("click something", state) is None


def test_vlm_grounder_returns_none_for_unknown_mark(tmp_path):
    screenshot_path = make_screenshot(tmp_path)
    state = state_with_icon_buttons(screenshot_path)
    grounder = VLMGrounder(vlm_client=FakeVLMClient(mark=99))

    assert grounder.ground("click something", state) is None


def test_planner_falls_back_to_vlm_when_model_gives_no_target_id(tmp_path):
    screenshot_path = make_screenshot(tmp_path)
    state = state_with_icon_buttons(screenshot_path)

    class GuessesCoordinatesClient:
        def decide_next_action(self, task, ui_state, history, app_memory=None, task_plan=None):
            return {
                "action": "click",
                "x": 85,
                "y": 25,
                "reason": "Click the search icon based on the screenshot.",
                "risk_level": "low",
            }

    planner = StepwiseLLMPlanner(
        llm_client=GuessesCoordinatesClient(),
        vlm_grounder=VLMGrounder(vlm_client=FakeVLMClient(mark=2)),
    )

    action = planner.next_action("打开搜索", state, history=[])

    assert action.action.value == "click"
    assert action.target_id == "e2"


def test_planner_keeps_model_target_id_when_already_resolvable(tmp_path):
    screenshot_path = make_screenshot(tmp_path)
    state = state_with_icon_buttons(screenshot_path)
    fake_vlm = FakeVLMClient(mark=2)

    class ResolvableTargetClient:
        def decide_next_action(self, task, ui_state, history, app_memory=None, task_plan=None):
            return {"action": "click", "target_id": "e1", "reason": "click first icon", "risk_level": "low"}

    planner = StepwiseLLMPlanner(
        llm_client=ResolvableTargetClient(),
        vlm_grounder=VLMGrounder(vlm_client=fake_vlm),
    )

    action = planner.next_action("打开搜索", state, history=[])

    assert action.target_id == "e1"
    assert fake_vlm.calls == []
