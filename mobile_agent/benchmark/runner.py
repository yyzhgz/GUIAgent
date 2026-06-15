"""Benchmark runner."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from mobile_agent.benchmark.metrics import Metrics
from mobile_agent.benchmark.registry import TaskRegistry
from mobile_agent.benchmark.report import BenchmarkReport
from mobile_agent.benchmark.task import BenchmarkTask
from mobile_agent.utils.time import utc_now_iso


AgentCallable = Callable[[BenchmarkTask, Path], dict[str, Any]]


class BenchmarkRunner:
    def __init__(
        self,
        task_dir: str | Path,
        output_dir: str | Path = "runs",
        config: str | None = None,
        dry_run: bool = False,
        agent_callable: AgentCallable | None = None,
    ) -> None:
        self.task_dir = Path(task_dir)
        self.output_dir = Path(output_dir)
        self.config = config
        self.dry_run = dry_run
        self.agent_callable = agent_callable or self._run_agent_subprocess

    def run(self) -> dict[str, Any]:
        tasks = TaskRegistry(self.task_dir).load()
        benchmark_dir = self.output_dir / f"benchmark_{utc_now_iso().replace(':', '-').replace('.', '-')}"
        benchmark_dir.mkdir(parents=True, exist_ok=True)

        results = []
        for task in tasks:
            task_run_dir = benchmark_dir / task.id
            started = time.perf_counter()
            result = self.agent_callable(task, task_run_dir)
            result["latency_seconds"] = round(time.perf_counter() - started, 4)
            result.setdefault("id", task.id)
            result.setdefault("name", task.name)
            result.setdefault("goal", task.goal)
            results.append(result)

        payload = {
            "benchmark_dir": str(benchmark_dir),
            "task_dir": str(self.task_dir),
            "generated_at": utc_now_iso(),
            "metrics": Metrics().compute(results),
            "tasks": results,
        }
        payload["report_paths"] = BenchmarkReport().write(benchmark_dir, payload)
        return payload

    def _run_agent_subprocess(self, task: BenchmarkTask, run_dir: Path) -> dict[str, Any]:
        command = [
            sys.executable,
            "scripts/run_agent.py",
            "--task",
            task.goal,
            "--run-dir",
            str(run_dir),
            "--max-steps",
            str(task.max_steps),
        ]
        if self.config:
            command.extend(["--config", self.config])
        if self.dry_run:
            command.append("--dry-run")

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        parsed = self._parse_stdout(completed.stdout)
        summary = parsed if isinstance(parsed, dict) else {}
        trajectory_records = self._load_trajectory(summary.get("trajectory_path"))
        status = "success" if completed.returncode == 0 else summary.get("status", "failed")
        return {
            "id": task.id,
            "name": task.name,
            "goal": task.goal,
            "success": completed.returncode == 0,
            "exit_code": completed.returncode,
            "status": status,
            "run_dir": summary.get("run_dir", str(run_dir)),
            "executed_steps": summary.get("executed_steps", 0),
            "planned_steps": summary.get("planned_steps", 0),
            "trajectory_path": summary.get("trajectory_path"),
            "results": summary.get("results", []),
            "verifications": summary.get("verifications", []),
            "reflections": summary.get("reflections", []),
            "trajectory_records": trajectory_records,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
        }

    def _parse_stdout(self, stdout: str) -> dict[str, Any] | None:
        start = stdout.find("{")
        end = stdout.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return None
        try:
            return json.loads(stdout[start : end + 1])
        except json.JSONDecodeError:
            return None

    def _load_trajectory(self, path: str | None) -> list[dict[str, Any]]:
        if not path:
            return []
        trajectory_path = Path(path)
        if not trajectory_path.exists():
            return []
        records = []
        for line in trajectory_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
        return records
