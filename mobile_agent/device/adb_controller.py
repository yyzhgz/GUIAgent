"""ADB wrapper used by the agent.

The controller keeps ADB calls small and explicit so higher-level modules can
handle missing devices gracefully during offline development.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from mobile_agent.core.exceptions import ADBError, DeviceNotFoundError
from mobile_agent.core.schema import DeviceInfo


class ADBController:
    def __init__(self, adb_path: str = "adb", serial: str | None = None, timeout: int = 15) -> None:
        self.adb_path = adb_path
        self.serial = serial
        self.timeout = timeout

    def run(self, *args: str, binary: bool = False, check: bool = True) -> str | bytes:
        command = [self.adb_path]
        if self.serial:
            command.extend(["-s", self.serial])
        command.extend(args)

        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                timeout=self.timeout,
            )
        except FileNotFoundError as exc:
            raise ADBError(f"ADB executable not found: {self.adb_path}") from exc
        except subprocess.TimeoutExpired as exc:
            raise ADBError(f"ADB command timed out: {' '.join(command)}") from exc

        if check and result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace").strip()
            raise ADBError(stderr or f"ADB command failed: {' '.join(command)}")

        return result.stdout if binary else result.stdout.decode("utf-8", errors="replace")

    def list_devices(self) -> list[DeviceInfo]:
        output = self.run("devices", "-l")
        devices: list[DeviceInfo] = []
        for line in str(output).splitlines()[1:]:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            serial = parts[0]
            state = parts[1] if len(parts) > 1 else "unknown"
            details = {
                key: value
                for item in parts[2:]
                if ":" in item
                for key, value in [item.split(":", 1)]
            }
            devices.append(
                DeviceInfo(
                    serial=serial,
                    state=state,
                    model=details.get("model"),
                    product=details.get("product"),
                    device=details.get("device"),
                )
            )
        return devices

    def ensure_device(self) -> DeviceInfo:
        devices = [device for device in self.list_devices() if device.state == "device"]
        if self.serial:
            for device in devices:
                if device.serial == self.serial:
                    return device
            raise DeviceNotFoundError(f"Device serial not available: {self.serial}")
        if not devices:
            raise DeviceNotFoundError("No online Android device or emulator found.")
        self.serial = devices[0].serial
        return devices[0]

    def get_current_activity(self) -> str | None:
        output = self.shell("dumpsys", "window", "windows", check=False)
        for line in str(output).splitlines():
            if "mCurrentFocus" in line or "mFocusedApp" in line:
                return line.strip()
        return None

    def shell(self, *args: str, check: bool = True) -> str:
        return str(self.run("shell", *args, check=check))

    def screenshot(self, output_path: str | Path) -> Path:
        self.ensure_device()
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.run("exec-out", "screencap", "-p", binary=True)
        path.write_bytes(bytes(data))
        return path

    def dump_uiautomator_xml(self, output_path: str | Path) -> Path:
        self.ensure_device()
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        remote_path = "/sdcard/window_dump.xml"
        try:
            self.shell("uiautomator", "dump", remote_path)
            xml = self.run("exec-out", "cat", remote_path)
            path.write_text(str(xml), encoding="utf-8")
            return path
        except ADBError:
            return self._dump_uiautomator_xml_via_uiautomator2(path)

    def _dump_uiautomator_xml_via_uiautomator2(self, path: Path) -> Path:
        try:
            import uiautomator2 as u2
        except ImportError as exc:
            raise ADBError("uiautomator dump failed, and uiautomator2 is not installed.") from exc

        try:
            device = u2.connect(self.serial) if self.serial else u2.connect()
            xml = device.dump_hierarchy()
        except Exception as exc:
            raise ADBError(f"uiautomator dump failed, and uiautomator2 dump_hierarchy failed: {exc}") from exc

        if not xml:
            raise ADBError("uiautomator2 dump_hierarchy returned empty XML.")
        path.write_text(str(xml), encoding="utf-8")
        return path

    def tap(self, x: int, y: int) -> None:
        self.ensure_device()
        self.shell("input", "tap", str(x), str(y))

    def input_text(self, text: str) -> str:
        self.ensure_device()
        errors: list[str] = []
        try:
            return self._input_text_via_uiautomator2(text)
        except ADBError as exc:
            errors.append(str(exc))

        if text.isascii():
            try:
                return self._input_text_via_shell(text)
            except ADBError as exc:
                errors.append(str(exc))
                raise ADBError("Unable to input ASCII text. " + " | ".join(errors)) from exc

        for method in (self._input_text_via_adb_keyboard, self._input_text_via_clipboard):
            try:
                return method(text)
            except ADBError as exc:
                errors.append(str(exc))
        raise ADBError("Unable to input non-ASCII text. Tried uiautomator2, ADBKeyboard, and clipboard paste. " + " | ".join(errors))

    def _input_text_via_uiautomator2(self, text: str) -> str:
        try:
            import uiautomator2 as u2
        except ImportError as exc:
            raise ADBError("uiautomator2 is not installed.") from exc

        try:
            device = u2.connect(self.serial) if self.serial else u2.connect()
            try:
                device.set_fastinput_ime(True)
                time.sleep(0.1)
            except Exception:
                pass
            device.send_keys(text, clear=False)
            return "uiautomator2 send_keys"
        except Exception as exc:
            raise ADBError(f"uiautomator2 input failed: {exc}") from exc

    def _input_text_via_shell(self, text: str) -> str:
        escaped = text.replace(" ", "%s")
        try:
            self.shell("input", "text", escaped)
            return "adb shell input text"
        except ADBError:
            return self._input_text_via_clipboard(text)

    def _input_text_via_adb_keyboard(self, text: str) -> str:
        adb_ime = "com.android.adbkeyboard/.AdbIME"
        imes = self.shell("ime", "list", "-s", check=False)
        if adb_ime not in imes:
            raise ADBError("ADBKeyboard IME is not installed.")

        previous_ime = self.shell("settings", "get", "secure", "default_input_method", check=False).strip()
        try:
            if previous_ime != adb_ime:
                self.shell("ime", "set", adb_ime)
                time.sleep(0.2)
            self.shell("am", "broadcast", "-a", "ADB_INPUT_TEXT", "--es", "msg", text)
            return "ADBKeyboard broadcast"
        finally:
            if previous_ime and previous_ime != adb_ime:
                self.shell("ime", "set", previous_ime, check=False)

    def _input_text_via_clipboard(self, text: str) -> str:
        self.shell("cmd", "clipboard", "set", "text", text)
        time.sleep(0.1)
        self.shell("input", "keyevent", "279")
        return "clipboard paste"

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        self.ensure_device()
        self.shell("input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms))

    def press_enter(self) -> None:
        self.ensure_device()
        self.shell("input", "keyevent", "ENTER")

    def press_search(self) -> str:
        self.ensure_device()
        try:
            import uiautomator2 as u2

            device = u2.connect(self.serial) if self.serial else u2.connect()
            device.press("Search")
            return "uiautomator2 press search"
        except Exception:
            self.shell("input", "keyevent", "ENTER")
            return "enter key fallback"

    def back(self) -> None:
        self.ensure_device()
        self.shell("input", "keyevent", "BACK")

    def home(self) -> None:
        self.ensure_device()
        self.shell("input", "keyevent", "HOME")
