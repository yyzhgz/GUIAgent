from scripts.chat_agent import classify_intent


def test_chat_intent_for_greeting_and_architecture_question():
    assert classify_intent("hello") == "chat"
    assert classify_intent("Is this Agent Loop ReAct or PE architecture?") == "chat"


def test_observe_intent_for_current_screen_question():
    assert classify_intent("\u5f53\u524d\u754c\u9762\u6709\u54ea\u4e9bAPP\u53ef\u4ee5\u70b9\u51fb") == "observe"


def test_act_intent_for_device_operation():
    assert classify_intent("\u6253\u5f00\u97f3\u4e50\uff0c\u641c\u7d22\u5468\u6770\u4f26\uff0c\u70b9\u51fb\u7b2c\u4e00\u9996\u6b4c\u64ad\u653e") == "act"


def test_act_intent_takes_priority_over_app_observation_fallback():
    assert classify_intent("\u70b9\u5f00\u864e\u7259APP\uff0c\u641c\u7d22\u864e\u7259\u5c0f\u9524\u513f\uff0c\u5e76\u70b9\u5f00\u7b2c\u4e00\u4e2a\u5185\u5bb9") == "act"
    assert classify_intent("open Huya app and search Agent") == "act"
