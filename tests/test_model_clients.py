import os

from mobile_agent.core.config import load_config
from mobile_agent.core.schema import UIElement, UIState
from mobile_agent.models.deepseek_client import DeepSeekClient
from mobile_agent.models.factory import build_llm_client
from mobile_agent.models.json_utils import extract_json_object, normalize_action_list
from mobile_agent.models.mock_client import MockLLMClient
from mobile_agent.models.qwen_vl_client import QwenVLClient
from mobile_agent.planning.llm_planner import LLMPlanner


def sample_state():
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


def test_config_loads_llm_and_vlm_sections():
    config = load_config("configs/default.yaml")

    assert config.llm["provider"] == "deepseek"
    assert config.vlm["enabled"] is False


def test_factory_uses_mock_when_deepseek_key_missing(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    client = build_llm_client({"provider": "deepseek", "enabled": True, "fallback_to_mock": True})

    assert isinstance(client, MockLLMClient)


def test_deepseek_availability_depends_on_api_key(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert DeepSeekClient(api_key=None).is_available() is False

    assert DeepSeekClient(api_key="sk-test").is_available() is True


def test_mock_client_returns_structured_actions():
    actions = MockLLMClient().plan_actions("点击搜索框并输入咖啡", sample_state())

    assert actions[0]["action"] == "click"
    assert actions[1]["action"] == "input"
    assert actions[-1]["action"] == "done"


def test_llm_planner_parses_structured_json_actions():
    actions = LLMPlanner(llm_client=MockLLMClient()).plan("点击搜索框并输入咖啡", sample_state())

    assert actions[0].action.value == "click"
    assert actions[1].text == "咖啡"


def test_llm_planner_completes_direct_search_query_when_model_only_clicks():
    class ClickOnlyClient(MockLLMClient):
        def plan_actions(self, task, ui_state, app_memory=None):
            return [{"action": "click", "target_id": "e1", "reason": "open search", "risk_level": "low"}]

    actions = LLMPlanner(llm_client=ClickOnlyClient()).plan("搜索周杰伦", sample_state())

    assert [action.action.value for action in actions] == ["click", "input", "done"]
    assert actions[1].text == "周杰伦"
    assert actions[1].target_id is None


def test_json_utils_extracts_actions_list_from_markdown():
    payload = extract_json_object('```json\n{"actions":[{"action":"done","reason":"ok"}]}\n```')
    actions = normalize_action_list(payload)

    assert actions == [{"action": "done", "reason": "ok"}]


def test_qwen_vl_placeholder_is_disabled():
    assert QwenVLClient().is_available() is False
