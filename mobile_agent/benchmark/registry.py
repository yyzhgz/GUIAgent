"""Load benchmark tasks from YAML files."""

from __future__ import annotations

from pathlib import Path

import yaml

from mobile_agent.benchmark.task import BenchmarkTask


class TaskRegistry:
    def __init__(self, task_dir: str | Path) -> None:
        self.task_dir = Path(task_dir)

    def load(self) -> list[BenchmarkTask]:
        tasks: list[BenchmarkTask] = []
        for path in sorted(self.task_dir.glob("*.yaml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            tasks.append(BenchmarkTask.from_dict(data))
        return tasks

