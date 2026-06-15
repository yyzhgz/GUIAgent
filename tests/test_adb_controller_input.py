from types import SimpleNamespace

from mobile_agent.core.schema import DeviceInfo
from mobile_agent.device.adb_controller import ADBController


class FakeADBController(ADBController):
    def __init__(self):
        super().__init__(adb_path="adb", serial="device-1")
        self.shell_calls = []

    def ensure_device(self):
        return DeviceInfo(serial="device-1", state="device")

    def shell(self, *args: str, check: bool = True) -> str:
        self.shell_calls.append(args)
        if args == ("ime", "list", "-s"):
            return ""
        return ""


def test_input_text_prefers_uiautomator2(monkeypatch):
    sent = {}

    class FakeU2Device:
        def set_fastinput_ime(self, enabled):
            sent["ime"] = enabled

        def send_keys(self, text, clear=False):
            sent["text"] = text
            sent["clear"] = clear

    monkeypatch.setitem(
        __import__("sys").modules,
        "uiautomator2",
        SimpleNamespace(connect=lambda serial=None: FakeU2Device()),
    )

    controller = FakeADBController()
    method = controller.input_text("周杰伦")

    assert method == "uiautomator2 send_keys"
    assert sent == {"ime": True, "text": "周杰伦", "clear": False}
    assert controller.shell_calls == []


def test_input_text_falls_back_when_uiautomator2_fails(monkeypatch):
    monkeypatch.setitem(
        __import__("sys").modules,
        "uiautomator2",
        SimpleNamespace(connect=lambda serial=None: (_ for _ in ()).throw(RuntimeError("offline"))),
    )

    controller = FakeADBController()
    method = controller.input_text("周杰伦")

    assert method == "clipboard paste"
    assert ("cmd", "clipboard", "set", "text", "周杰伦") in controller.shell_calls
    assert ("input", "keyevent", "279") in controller.shell_calls
