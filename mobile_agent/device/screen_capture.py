"""Screen capture helpers."""

from __future__ import annotations

from pathlib import Path

from mobile_agent.device.adb_controller import ADBController


class ScreenCapture:
    def __init__(self, adb: ADBController) -> None:
        self.adb = adb

    def save(self, output_path: str | Path) -> Path:
        return self.adb.screenshot(output_path)

