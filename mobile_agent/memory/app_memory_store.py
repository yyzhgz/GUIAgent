"""Persist app-level exploration memory."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mobile_agent.utils.json import read_json, write_json


class AppMemoryStore:
    def __init__(self, path: str | Path = "memory/app_memory.json") -> None:
        self.path = Path(path)

    def save(self, memory: dict[str, Any]) -> Path:
        return write_json(self.path, memory)

    def load(self) -> dict[str, Any] | None:
        if not self.path.exists():
            return None
        return read_json(self.path)

