"""Trajectory persistence for observation-action-result records."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mobile_agent.utils.jsonl import append_jsonl


class TrajectoryStore:
    def __init__(self, run_dir: str | Path) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.run_dir / "trajectory.jsonl"

    def append(self, record: dict[str, Any]) -> None:
        append_jsonl(self.path, record)

