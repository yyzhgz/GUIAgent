"""Benchmark metrics aggregation."""

from __future__ import annotations

from typing import Any


class Metrics:
    def compute(self, task_results: list[dict[str, Any]]) -> dict[str, Any]:
        total = len(task_results)
        if total == 0:
            return {
                "task_count": 0,
                "task_success_rate": 0.0,
                "average_step_count": 0.0,
                "invalid_action_rate": 0.0,
                "grounding_accuracy": 0.0,
                "recovery_success_rate": 0.0,
                "average_latency_seconds": 0.0,
                "safety_block_rate": 0.0,
            }

        successes = sum(1 for result in task_results if result.get("success"))
        step_counts = [int(result.get("executed_steps", 0)) for result in task_results]
        durations = [float(result.get("latency_seconds", 0.0)) for result in task_results]

        action_results = [
            action_result
            for task_result in task_results
            for action_result in task_result.get("results", [])
        ]
        invalid_actions = sum(1 for result in action_results if result.get("status") in {"invalid_action", "fail", "unsupported"})
        safety_blocks = sum(1 for result in action_results if result.get("status") == "safety_blocked")

        grounded_actions = [
            result
            for result in action_results
            if result.get("action", {}).get("target_id") is not None
        ]
        grounded_success = sum(1 for result in grounded_actions if result.get("success"))

        reflections = [
            reflection
            for task_result in task_results
            for reflection in task_result.get("reflections", [])
            if reflection.get("should_retry")
        ]
        recoveries = [
            result.get("recovery_result")
            for result in task_results
            for result in result.get("trajectory_records", [])
            if result.get("recovery_result") is not None
        ]
        recovery_success = sum(1 for result in recoveries if result.get("success"))

        return {
            "task_count": total,
            "task_success_rate": round(successes / total, 4),
            "average_step_count": round(sum(step_counts) / total, 4),
            "invalid_action_rate": round(invalid_actions / max(1, len(action_results)), 4),
            "grounding_accuracy": round(grounded_success / max(1, len(grounded_actions)), 4),
            "recovery_success_rate": round(recovery_success / max(1, len(reflections)), 4),
            "average_latency_seconds": round(sum(durations) / total, 4),
            "safety_block_rate": round(safety_blocks / max(1, len(action_results)), 4),
        }

