"""Screenshot observation collector."""

from __future__ import annotations

from pathlib import Path

from mobile_agent.device.adb_controller import ADBController


class ScreenshotObserver:
    def __init__(self, adb: ADBController) -> None:
        self.adb = adb

    def collect(self, output_dir: str | Path) -> dict:
        output_path = Path(output_dir) / "screenshot.png"
        self.adb.screenshot(output_path)
        return {"screenshot_path": str(output_path)}

