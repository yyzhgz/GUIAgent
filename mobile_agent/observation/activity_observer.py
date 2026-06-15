"""Activity observation collector."""

from __future__ import annotations

from mobile_agent.device.adb_controller import ADBController


class ActivityObserver:
    def __init__(self, adb: ADBController) -> None:
        self.adb = adb

    def collect(self) -> dict:
        return {"activity": self.adb.get_current_activity()}

