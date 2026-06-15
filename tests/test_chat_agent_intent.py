from scripts.chat_agent import classify_intent


def test_chat_intent_for_greeting_and_architecture_question():
    assert classify_intent("你好") == "chat"
    assert classify_intent("我想知道这个Agent Loop是React还是PE架构") == "chat"


def test_observe_intent_for_current_screen_question():
    assert classify_intent("帮我查看当前界面有哪些APP可以点击") == "observe"


def test_act_intent_for_device_operation():
    assert classify_intent("打开音乐，搜索周杰伦，点击第一首歌播放") == "act"
