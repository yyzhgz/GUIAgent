"""Stepwise observe-decide-act runner."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mobile_agent.core.config import AgentConfig
from mobile_agent.core.exceptions import ActionValidationError
from mobile_agent.core.schema import ActionType, AgentAction, ExecutionResult, UIState, VerificationResult
from mobile_agent.device.adb_controller import ADBController
from mobile_agent.execution.action_executor import ActionExecutor
from mobile_agent.memory.trajectory_store import TrajectoryStore
from mobile_agent.planning.stepwise_planner import StepwiseLLMPlanner
from mobile_agent.reflection.recovery_policy import RecoveryPolicy
from mobile_agent.ui_state.io import load_ui_state
from mobile_agent.utils.json import write_json
from mobile_agent.utils.time import utc_now_iso
from mobile_agent.verification.task_success import TaskSuccessChecker
from mobile_agent.verification.verifier import Verifier
from scripts.collect_observation import collect


class StepwiseAgentRunner:
    def __init__(
        self,
        task: str,
        config: AgentConfig,
        run_dir: str | Path,
        app_memory: dict | None = None,
        dry_run: bool = False,
        max_steps: int = 8,
    ) -> None:
        self.task = task
        self.config = config
        self.run_dir = Path(run_dir)
        self.app_memory = app_memory
        self.dry_run = dry_run
        self.max_steps = max_steps
        self.adb = ADBController(adb_path=config.adb_path, serial=config.default_device_serial)
        self.trajectory = TrajectoryStore(self.run_dir)
        self.planner = StepwiseLLMPlanner(llm_config=config.llm)
        self.executor = ActionExecutor(self.adb)
        self.verifier = Verifier()
        self.recovery_policy = RecoveryPolicy()
        self.success_checker = TaskSuccessChecker()

    def run(self) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        verifications: list[dict[str, Any]] = []
        reflections: list[dict[str, Any]] = []
        history: list[dict[str, Any]] = []
        metadata = None
        current_state_path = None
        stop_reason = None

        for step_index in range(1, self.max_steps + 1):
            before_dir = self.run_dir / "steps" / f"step_{step_index:03d}" / "before"
            before_state_path = before_dir / "ui_state.json"
            metadata, before_state, before_error = self._collect_state(before_dir, before_state_path)
            current_state_path = before_state_path if before_state else current_state_path
            if before_state is None:
                stop_reason = "observation_failed"
                self._append_failure(
                    step_index,
                    "observation_failed",
                    before_error or "Failed to collect before-state UIState.",
                    history,
                    results,
                    verifications,
                    reflections,
                    before_state_path,
                )
                break

            action = self.planner.next_action(self.task, before_state, history=history, app_memory=self.app_memory)
            action_data = action.to_dict()
            after_state = None
            after_state_path = None
            recovery_result_data = None

            if self.dry_run:
                result_data = {
                    "success": True,
                    "status": "dry_run",
                    "message": "Action planned but not executed.",
                    "executed": False,
                    "action": action_data,
                }
                verification_data = {
                    "status": "dry_run",
                    "success": True,
                    "reason": "Dry run does not collect after-state.",
                    "diff": None,
                }
                reflection_data = {
                    "error_type": "none",
                    "recovery_action": None,
                    "reason": "Reflection skipped.",
                    "should_retry": False,
                }
            else:
                try:
                    result = self.executor.execute(action, before_state)
                except ActionValidationError as exc:
                    result = ExecutionResult(False, action, "invalid_action", str(exc), executed=False)
                result_data = result.to_dict()
                if action.action not in {ActionType.DONE, ActionType.FAIL} and result.success:
                    after_dir = self.run_dir / "steps" / f"step_{step_index:03d}" / "after"
                    after_state_path = after_dir / "ui_state.json"
                    after_metadata, after_state, after_error = self._collect_state(after_dir, after_state_path)
                    metadata = after_metadata or metadata
                    current_state_path = after_state_path if after_state else current_state_path
                    if after_state is None:
                        verification_data = {
                            "status": "missing_after_state",
                            "success": False,
                            "reason": after_error or "Action executed, but after-state UIState was not collected.",
                            "diff": None,
                        }
                        reflection_data = {
                            "error_type": "missing_after_state",
                            "recovery_action": None,
                            "reason": verification_data["reason"],
                            "should_retry": False,
                        }
                    else:
                        verification = self.verifier.verify(before_state, after_state, action, result)
                        verification_data = verification.to_dict()
                        reflection = self.recovery_policy.reflect(verification, action, before_state, after_state)
                        reflection_data = reflection.to_dict()
                        if reflection.recovery_action:
                            recovery_result = self.executor.execute(reflection.recovery_action, after_state)
                            recovery_result_data = recovery_result.to_dict()
                else:
                    verification = self.verifier.verify(before_state, None, action, result)
                    verification_data = verification.to_dict()
                    reflection = self.recovery_policy.reflect(verification, action, before_state, None)
                    reflection_data = reflection.to_dict()

            record = {
                "step": step_index,
                "timestamp": utc_now_iso(),
                "task": self.task,
                "screen_id": before_state.screen_id,
                "before_state_path": str(before_state_path),
                "after_state_path": str(after_state_path) if after_state_path else None,
                "history_before": history[-6:],
                "action": action_data,
                "result": result_data,
                "verification": verification_data,
                "reflection": reflection_data,
                "recovery_result": recovery_result_data,
            }
            self.trajectory.append(record)
            history.append(record)
            results.append(result_data)
            verifications.append(verification_data)
            reflections.append(reflection_data)

            if action.action in {ActionType.DONE, ActionType.FAIL}:
                stop_reason = action.action.value
                break
            terminal_failure = self._terminal_failure_status(result_data, verification_data, reflection_data)
            if terminal_failure:
                stop_reason = terminal_failure
                break
            if after_state is not None and result_data.get("success"):
                task_done, task_done_reason = self.success_checker.is_complete(self.task, after_state, history, action)
                if task_done:
                    stop_reason = "done"
                    self._append_done(
                        step_index + 1,
                        task_done_reason,
                        history,
                        results,
                        verifications,
                        reflections,
                        after_state_path or current_state_path,
                    )
                    break
            if verification_data.get("status") == "missing_after_state":
                stop_reason = "missing_after_state"
                self._append_failure(
                    step_index + 1,
                    "missing_after_state",
                    verification_data.get("reason") or "Failed to collect after-state UIState.",
                    history,
                    results,
                    verifications,
                    reflections,
                    after_state_path,
                )
                break
            if verification_data.get("status") == "no_results":
                stop_reason = "no_results"
                self._append_failure(
                    step_index + 1,
                    "no_results",
                    "The search produced no matching results, so there is no first result to click.",
                    history,
                    results,
                    verifications,
                    reflections,
                    after_state_path or current_state_path,
                )
                break
            if self._should_abort_for_no_progress(history):
                stop_reason = "repeated_no_change"
                self._append_failure(
                    step_index + 1,
                    "repeated_no_change",
                    "Several consecutive steps produced no meaningful UI change; stopped to avoid a loop.",
                    history,
                    results,
                    verifications,
                    reflections,
                    current_state_path,
                )
                break
            if self._should_abort_for_repeated_click(history):
                stop_reason = "repeated_click"
                self._append_failure(
                    step_index + 1,
                    "repeated_click",
                    "The planner repeatedly clicked the same location without completing the task.",
                    history,
                    results,
                    verifications,
                    reflections,
                    after_state_path or current_state_path,
                )
                break

        if stop_reason is None:
            stop_reason = "max_steps_reached"
            self._append_failure(
                len(results) + 1,
                "max_steps_reached",
                f"Reached max_steps={self.max_steps}, but the model did not return done and the task was not verified complete.",
                history,
                results,
                verifications,
                reflections,
                current_state_path,
            )

        success = bool(results and results[-1].get("success") and results[-1].get("status") == "done")
        summary = {
            "task": self.task,
            "run_dir": str(self.run_dir),
            "success": success,
            "status": "success" if success else stop_reason,
            "stop_reason": stop_reason,
            "observation": metadata,
            "planned_steps": len(results),
            "executed_steps": len([result for result in results if result.get("executed")]),
            "max_steps": self.max_steps,
            "latest_state_path": str(current_state_path) if current_state_path else None,
            "trajectory_path": str(self.trajectory.path),
            "results": results,
            "verifications": verifications,
            "reflections": reflections,
        }
        write_json(self.run_dir / "summary.json", summary)
        return summary

    def _collect_state(self, output_dir: Path, state_path: Path) -> tuple[dict[str, Any], UIState | None, str | None]:
        metadata = collect(self.adb, output_dir, state_path)
        if not metadata.get("ui_state_path") or not state_path.exists():
            reason = metadata.get("ui_state_error") or metadata.get("uiautomator_xml_error") or "UIState file was not created."
            return metadata, None, reason
        try:
            return metadata, load_ui_state(state_path), None
        except Exception as exc:
            return metadata, None, f"Failed to load UIState: {exc}"

    def _should_abort_for_no_progress(self, history: list[dict[str, Any]]) -> bool:
        recent = history[-2:]
        if len(recent) < 2:
            return False
        return all(record.get("verification", {}).get("status") == "no_change" for record in recent)

    def _terminal_failure_status(
        self,
        result: dict[str, Any],
        verification: dict[str, Any],
        reflection: dict[str, Any],
    ) -> str | None:
        if result.get("success"):
            return None
        if reflection.get("recovery_action") or reflection.get("should_retry"):
            return None

        status = verification.get("status") or result.get("status")
        if status in {"no_change", "popup_blocked", "target_not_found", "wrong_page"}:
            return None
        if status and status not in {"dry_run"}:
            return str(status)
        return None

    def _should_abort_for_repeated_click(self, history: list[dict[str, Any]]) -> bool:
        recent_clicks = [
            record
            for record in history[-4:]
            if record.get("action", {}).get("action") == "click" and record.get("result", {}).get("executed")
        ]
        if len(recent_clicks) < 3:
            return False
        points = []
        for record in recent_clicks[-3:]:
            message = record.get("result", {}).get("message", "")
            if "clicked at" not in message:
                return False
            points.append(message)
        return len(set(points)) == 1

    def _append_failure(
        self,
        step_index: int,
        status: str,
        reason: str,
        history: list[dict[str, Any]],
        results: list[dict[str, Any]],
        verifications: list[dict[str, Any]],
        reflections: list[dict[str, Any]],
        current_state_path: Path | None,
    ) -> None:
        action = AgentAction(action=ActionType.FAIL, reason=reason)
        result = ExecutionResult(False, action, status, reason, executed=False)
        verification = VerificationResult(status=status, success=False, reason=reason)
        reflection = {
            "error_type": status,
            "recovery_action": None,
            "reason": reason,
            "should_retry": False,
        }
        record = {
            "step": step_index,
            "timestamp": utc_now_iso(),
            "task": self.task,
            "screen_id": None,
            "before_state_path": str(current_state_path) if current_state_path else None,
            "after_state_path": None,
            "history_before": history[-6:],
            "action": action.to_dict(),
            "result": result.to_dict(),
            "verification": verification.to_dict(),
            "reflection": reflection,
            "recovery_result": None,
        }
        self.trajectory.append(record)
        history.append(record)
        results.append(result.to_dict())
        verifications.append(verification.to_dict())
        reflections.append(reflection)

    def _append_done(
        self,
        step_index: int,
        reason: str,
        history: list[dict[str, Any]],
        results: list[dict[str, Any]],
        verifications: list[dict[str, Any]],
        reflections: list[dict[str, Any]],
        current_state_path: Path | None,
    ) -> None:
        action = AgentAction(action=ActionType.DONE, reason=reason)
        result = ExecutionResult(True, action, "done", reason, executed=False)
        verification = VerificationResult(status="done", success=True, reason=reason)
        reflection = {
            "error_type": "none",
            "recovery_action": None,
            "reason": "Task-level success checker marked the task complete.",
            "should_retry": False,
        }
        record = {
            "step": step_index,
            "timestamp": utc_now_iso(),
            "task": self.task,
            "screen_id": None,
            "before_state_path": str(current_state_path) if current_state_path else None,
            "after_state_path": None,
            "history_before": history[-6:],
            "action": action.to_dict(),
            "result": result.to_dict(),
            "verification": verification.to_dict(),
            "reflection": reflection,
            "recovery_result": None,
        }
        self.trajectory.append(record)
        history.append(record)
        results.append(result.to_dict())
        verifications.append(verification.to_dict())
        reflections.append(reflection)
