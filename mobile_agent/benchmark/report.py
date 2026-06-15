"""Benchmark report writers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mobile_agent.utils.json import write_json


class BenchmarkReport:
    def write(self, output_dir: str | Path, payload: dict[str, Any]) -> dict[str, str]:
        report_dir = Path(output_dir)
        report_dir.mkdir(parents=True, exist_ok=True)
        json_path = write_json(report_dir / "benchmark_report.json", payload)
        md_path = report_dir / "benchmark_report.md"
        md_path.write_text(self._markdown(payload), encoding="utf-8")
        return {"json": str(json_path), "markdown": str(md_path)}

    def _markdown(self, payload: dict[str, Any]) -> str:
        metrics = payload.get("metrics", {})
        lines = [
            "# Benchmark Report",
            "",
            f"- Task count: {metrics.get('task_count', 0)}",
            f"- Task Success Rate: {metrics.get('task_success_rate', 0.0)}",
            f"- Average Step Count: {metrics.get('average_step_count', 0.0)}",
            f"- Invalid Action Rate: {metrics.get('invalid_action_rate', 0.0)}",
            f"- Grounding Accuracy: {metrics.get('grounding_accuracy', 0.0)}",
            f"- Recovery Success Rate: {metrics.get('recovery_success_rate', 0.0)}",
            f"- Average Latency Seconds: {metrics.get('average_latency_seconds', 0.0)}",
            f"- Safety Block Rate: {metrics.get('safety_block_rate', 0.0)}",
            "",
            "## Tasks",
            "",
            "| Task | Success | Steps | Status | Run Dir |",
            "| --- | --- | ---: | --- | --- |",
        ]
        for result in payload.get("tasks", []):
            lines.append(
                f"| {result.get('id')} | {result.get('success')} | {result.get('executed_steps', 0)} | "
                f"{result.get('status')} | {result.get('run_dir', '')} |"
            )
        lines.append("")
        return "\n".join(lines)

