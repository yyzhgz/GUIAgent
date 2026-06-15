"""Accessibility/uiautomator XML observation collector."""

from __future__ import annotations

from pathlib import Path

from mobile_agent.device.adb_controller import ADBController


class AccessibilityObserver:
    def __init__(self, adb: ADBController) -> None:
        self.adb = adb

    def collect(self, output_dir: str | Path) -> dict:
        output_path = Path(output_dir) / "window.xml"
        self.adb.dump_uiautomator_xml(output_path)
        return {"uiautomator_xml_path": str(output_path)}

