"""Thin input controller over ADB."""

from __future__ import annotations

from mobile_agent.device.adb_controller import ADBController


class InputController:
    def __init__(self, adb: ADBController) -> None:
        self.adb = adb

    def tap(self, x: int, y: int) -> None:
        self.adb.tap(x, y)

    def input_text(self, text: str) -> None:
        self.adb.input_text(text)

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        self.adb.swipe(x1, y1, x2, y2, duration_ms)

    def back(self) -> None:
        self.adb.back()

