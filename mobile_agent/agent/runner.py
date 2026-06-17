"""Stepwise observe-decide-act runner."""

from __future__ import annotations

from pathlib import Path
import time
from typing import Any

from mobile_agent.core.config import AgentConfig
from mobile_agent.core.exceptions import ActionValidationError
from mobile_agent.core.schema import ActionType, AgentAction, ExecutionResult, UIState, VerificationResult
from mobile_agent.device.adb_controller import ADBController
from mobile_agent.execution.action_executor import ActionExecutor
from mobile_agent.memory.trajectory_store import TrajectoryStore
from mobile_agent.models.base import ModelClientError
from mobile_agent.planning.stepwise_planner import StepwiseLLMPlanner
from mobile_agent.reflection.recovery_policy import RecoveryPolicy
from mobile_agent.ui_state.io import load_ui_state
from mobile_agent.utils.json import read_json, write_json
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
        max_steps: int = 10,
    ) -> None:
        self.task = task
        self.config = config
        self.run_dir = Path(run_dir)
        self.app_memory = app_memory
        self.dry_run = dry_run
        self.max_steps = max_steps
        self.adb = ADBController(adb_path=config.adb_path, serial=config.default_device_serial)
        self.trajectory = TrajectoryStore(self.run_dir)
        self.planner = StepwiseLLMPlanner(llm_config=config.llm, vlm_config=config.vlm)
        self.executor = ActionExecutor(self.adb)
        self.verifier = Verifier()
        self.recovery_policy = RecoveryPolicy()
        self.success_checker = TaskSuccessChecker(llm_client=self.planner.llm_client)
        self.task_plan: dict[str, Any] | None = None
        self.pending_path = self.run_dir / "pending_confirmation.json"

    def run(self) -> dict[str, Any]:
        return self._run_loop(start_step=1, history=[], results=[], verifications=[], reflections=[], metadata=None, current_state_path=None)

    def resume(self, decision: str) -> dict[str, Any]:
        """Continue a run that paused on a safety_blocked action awaiting user confirmation.

        decision is one of "allow" (execute the pending action once, bypassing the safety
        block), "deny" (feed the rejection back to the planner and keep going), or "abort"
        (end the run as a user-initiated failure).
        """
        if not self.pending_path.exists():
            raise ValueError(f"No pending confirmation found in {self.run_dir}.")
        pending = read_json(self.pending_path)
        history: list[dict[str, Any]] = pending["history"]
        results: list[dict[str, Any]] = pending["results"]
        verifications: list[dict[str, Any]] = pending["verifications"]
        reflections: list[dict[str, Any]] = pending["reflections"]
        self.task_plan = pending.get("task_plan")
        self.app_memory = pending.get("app_memory") or self.app_memory
        step_index = pending["step_index"]
        before_state_path = Path(pending["before_state_path"])
        before_state = load_ui_state(before_state_path)
        action = AgentAction.from_dict(pending["action"])
        metadata = pending.get("metadata")
        self.pending_path.unlink(missing_ok=True)

        if decision == "abort":
            self._append_failure(
                step_index + 1,
                "user_aborted",
                "User aborted the task after a safety block.",
                history,
                results,
                verifications,
                reflections,
                before_state_path,
            )
            return self._finalize(results, verifications, reflections, metadata, before_state_path, "user_aborted")

        if decision == "deny":
            self._append_denied(step_index + 1, action, pending.get("risk_assessment"), history, results, verifications, reflections, before_state_path)
            return self._run_loop(
                start_step=step_index + 1,
                history=history,
                results=results,
                verifications=verifications,
                reflections=reflections,
                metadata=metadata,
                current_state_path=before_state_path,
            )

        if decision != "allow":
            raise ValueError(f"Unknown decision: {decision}")
        return self._run_loop(
            start_step=step_index + 1,
            history=history,
            results=results,
            verifications=verifications,
            reflections=reflections,
            metadata=metadata,
            current_state_path=before_state_path,
            forced_action=action,
            forced_before_state=before_state,
            forced_before_state_path=before_state_path,
        )

    def _run_loop(
        self,
        start_step: int,
        history: list[dict[str, Any]],
        results: list[dict[str, Any]],
        verifications: list[dict[str, Any]],
        reflections: list[dict[str, Any]],
        metadata: dict[str, Any] | None,
        current_state_path: Path | None,
        forced_action: AgentAction | None = None,
        forced_before_state: UIState | None = None,
        forced_before_state_path: Path | None = None,
        seen_screen_ids: set[str] | None = None,
    ) -> dict[str, Any]:
        stop_reason = None
        seen_screen_ids = seen_screen_ids if seen_screen_ids is not None else self._seen_screen_ids_from_history(history)

        for step_index in range(start_step, self.max_steps + 1):
            if forced_action is not None and step_index == start_step:
                before_state = forced_before_state
                before_state_path = forced_before_state_path
                action = forced_action
                action_data = action.to_dict()
                result = self.executor.execute(action, before_state, override_safety=True)
                result_data = result.to_dict()
                result_data["safety_override"] = True
                (
                    verification_data,
                    reflection_data,
                    after_state,
                    after_state_path,
                    recovery_result_data,
                    after_metadata,
                ) = self._handle_execution(step_index, before_state, action, result, seen_screen_ids)
                metadata = after_metadata or metadata
                current_state_path = after_state_path if after_state else current_state_path
                seen_screen_ids.add(before_state.screen_id)
                if after_state is not None:
                    seen_screen_ids.add(after_state.screen_id)
            else:
                before_dir = self.run_dir / "steps" / f"step_{step_index:03d}" / "before"
                before_state_path = before_dir / "ui_state.json"
                before_metadata, before_state, before_error = self._collect_state(before_dir, before_state_path)
                metadata = before_metadata or metadata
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

                if self.task_plan is None:
                    self.task_plan = self._decompose_task(before_state)

                action = self.planner.next_action(
                    self.task, before_state, history=history, app_memory=self.app_memory, task_plan=self.task_plan
                )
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
                    if result_data.get("status") == "safety_blocked":
                        return self._pause_for_confirmation(
                            step_index,
                            action,
                            result_data,
                            before_state,
                            before_state_path,
                            history,
                            results,
                            verifications,
                            reflections,
                            metadata,
                        )
                    (
                        verification_data,
                        reflection_data,
                        after_state,
                        after_state_path,
                        recovery_result_data,
                        after_metadata,
                    ) = self._handle_execution(step_index, before_state, action, result, seen_screen_ids)
                    metadata = after_metadata or metadata
                    current_state_path = after_state_path if after_state else current_state_path
                    seen_screen_ids.add(before_state.screen_id)
                    if after_state is not None:
                        seen_screen_ids.add(after_state.screen_id)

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
                if action.action == ActionType.DONE:
                    task_done, task_done_reason = self.success_checker.is_complete(
                        self.task, before_state, history[:-1], None, task_plan=self.task_plan
                    )
                    if not task_done:
                        stop_reason = "done_rejected"
                        self._append_failure(
                            step_index + 1,
                            "done_rejected",
                            f"Model returned done, but task-level verification failed: {task_done_reason}",
                            history,
                            results,
                            verifications,
                            reflections,
                            before_state_path,
                        )
                        break
                stop_reason = action.action.value
                break
            terminal_failure = self._terminal_failure_status(result_data, verification_data, reflection_data)
            if terminal_failure:
                stop_reason = terminal_failure
                break
            if after_state is not None and result_data.get("success"):
                task_done, task_done_reason = self.success_checker.is_complete(
                    self.task, after_state, history, action, task_plan=self.task_plan
                )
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

        return self._finalize(results, verifications, reflections, metadata, current_state_path, stop_reason)

    def _finalize(
        self,
        results: list[dict[str, Any]],
        verifications: list[dict[str, Any]],
        reflections: list[dict[str, Any]],
        metadata: dict[str, Any] | None,
        current_state_path: Path | None,
        stop_reason: str,
    ) -> dict[str, Any]:
        success = bool(results and results[-1].get("success") and results[-1].get("status") == "done")
        summary = {
            "task": self.task,
            "run_dir": str(self.run_dir),
            "success": success,
            "status": "success" if success else stop_reason,
            "stop_reason": stop_reason,
            "observation": metadata,
            "task_plan": self.task_plan,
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

    def _handle_execution(
        self,
        step_index: int,
        before_state: UIState,
        action: AgentAction,
        result: ExecutionResult,
        seen_screen_ids: set[str],
    ) -> tuple[dict[str, Any], dict[str, Any], UIState | None, Path | None, dict[str, Any] | None, dict[str, Any] | None]:
        """Collect after-state, verify, and reflect for an action that was actually executed (or done/fail).

        Returns (verification_data, reflection_data, after_state, after_state_path, recovery_result_data, metadata).
        """
        after_state: UIState | None = None
        after_state_path: Path | None = None
        recovery_result_data: dict[str, Any] | None = None
        metadata: dict[str, Any] | None = None

        if action.action not in {ActionType.DONE, ActionType.FAIL} and result.success:
            after_dir = self.run_dir / "steps" / f"step_{step_index:03d}" / "after"
            after_state_path = after_dir / "ui_state.json"
            after_metadata, after_state, after_error = self._collect_state(after_dir, after_state_path)
            metadata = after_metadata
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
                verification = self.verifier.verify(before_state, after_state, action, result, seen_screen_ids=seen_screen_ids)
                if self._should_reobserve_after_launch_click(before_state, action, verification):
                    time.sleep(2.0)
                    retry_metadata, retry_state, retry_error = self._collect_state(after_dir, after_state_path)
                    metadata = retry_metadata or metadata
                    if retry_state is not None:
                        after_state = retry_state
                        verification = self.verifier.verify(before_state, after_state, action, result, seen_screen_ids=seen_screen_ids)
                    elif retry_error:
                        verification.reason = f"{verification.reason} Re-observe failed: {retry_error}"
                verification_data = verification.to_dict()
                reflection = self.recovery_policy.reflect(verification, action, before_state, after_state)
                reflection_data = reflection.to_dict()
                if reflection.recovery_action:
                    recovery_result = self.executor.execute(reflection.recovery_action, after_state)
                    recovery_result_data = recovery_result.to_dict()
        else:
            verification = self.verifier.verify(before_state, None, action, result, seen_screen_ids=seen_screen_ids)
            verification_data = verification.to_dict()
            reflection = self.recovery_policy.reflect(verification, action, before_state, None)
            reflection_data = reflection.to_dict()

        return verification_data, reflection_data, after_state, after_state_path, recovery_result_data, metadata

    def _pause_for_confirmation(
        self,
        step_index: int,
        action: AgentAction,
        result_data: dict[str, Any],
        before_state: UIState,
        before_state_path: Path,
        history: list[dict[str, Any]],
        results: list[dict[str, Any]],
        verifications: list[dict[str, Any]],
        reflections: list[dict[str, Any]],
        metadata: dict[str, Any] | None,
    ) -> dict[str, Any]:
        risk_assessment = result_data.get("risk_assessment") or {}
        verification_data = {
            "status": "awaiting_confirmation",
            "success": False,
            "reason": risk_assessment.get("reason") or result_data.get("message"),
            "diff": None,
        }
        reflection_data = {
            "error_type": "safety_blocked",
            "recovery_action": None,
            "reason": "Paused for user confirmation; not a recoverable error.",
            "should_retry": False,
        }
        record = {
            "step": step_index,
            "timestamp": utc_now_iso(),
            "task": self.task,
            "screen_id": before_state.screen_id,
            "before_state_path": str(before_state_path),
            "after_state_path": None,
            "history_before": history[-6:],
            "action": action.to_dict(),
            "result": result_data,
            "verification": verification_data,
            "reflection": reflection_data,
            "recovery_result": None,
        }
        self.trajectory.append(record)
        history.append(record)
        results.append(result_data)
        verifications.append(verification_data)
        reflections.append(reflection_data)

        write_json(
            self.pending_path,
            {
                "step_index": step_index,
                "action": action.to_dict(),
                "risk_assessment": risk_assessment,
                "before_state_path": str(before_state_path),
                "history": history,
                "results": results,
                "verifications": verifications,
                "reflections": reflections,
                "task_plan": self.task_plan,
                "app_memory": self.app_memory,
                "metadata": metadata,
            },
        )
        summary = {
            "task": self.task,
            "run_dir": str(self.run_dir),
            "success": False,
            "status": "awaiting_confirmation",
            "stop_reason": "awaiting_confirmation",
            "observation": metadata,
            "task_plan": self.task_plan,
            "risk_assessment": risk_assessment,
            "pending_action": action.to_dict(),
            "pending_confirmation_path": str(self.pending_path),
            "planned_steps": len(results),
            "executed_steps": len([result for result in results if result.get("executed")]),
            "max_steps": self.max_steps,
            "latest_state_path": str(before_state_path),
            "trajectory_path": str(self.trajectory.path),
            "results": results,
            "verifications": verifications,
            "reflections": reflections,
        }
        write_json(self.run_dir / "summary.json", summary)
        return summary

    def _append_denied(
        self,
        step_index: int,
        action: AgentAction,
        risk_assessment: dict[str, Any] | None,
        history: list[dict[str, Any]],
        results: list[dict[str, Any]],
        verifications: list[dict[str, Any]],
        reflections: list[dict[str, Any]],
        before_state_path: Path,
    ) -> None:
        risk_assessment = risk_assessment or {}
        reason = (
            f"User denied this action because the safety policy flagged it as high-risk "
            f"(matched keywords: {risk_assessment.get('matched_keywords')}, reason: {risk_assessment.get('reason')}). "
            "Choose a different approach that does not require this action."
        )
        result = ExecutionResult(False, action, "user_denied_safety", reason, executed=False, risk_assessment=risk_assessment)
        verification = VerificationResult(status="user_denied_safety", success=False, reason=reason)
        reflection = {
            "error_type": "user_denied_safety",
            "recovery_action": None,
            "reason": reason,
            "should_retry": True,
        }
        record = {
            "step": step_index,
            "timestamp": utc_now_iso(),
            "task": self.task,
            "screen_id": None,
            "before_state_path": str(before_state_path),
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

    def _decompose_task(self, ui_state: UIState) -> dict[str, Any] | None:
        llm_client = self.planner.llm_client
        if llm_client is None or not llm_client.is_available():
            return None
        try:
            return llm_client.decompose_task(self.task, ui_state)
        except ModelClientError:
            return None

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
        no_progress_statuses = {"no_change", "revisited_screen"}
        return all(record.get("verification", {}).get("status") in no_progress_statuses for record in recent)

    @staticmethod
    def _seen_screen_ids_from_history(history: list[dict[str, Any]]) -> set[str]:
        seen: set[str] = set()
        for record in history:
            screen_id = record.get("screen_id")
            if screen_id:
                seen.add(screen_id)
            diff = (record.get("verification") or {}).get("diff") or {}
            if isinstance(diff, dict) and diff.get("after_screen_id"):
                seen.add(diff["after_screen_id"])
        return seen

    def _should_reobserve_after_launch_click(self, before_state: UIState, action: AgentAction, verification: VerificationResult) -> bool:
        if verification.status != "no_change" or action.action != ActionType.CLICK:
            return False
        if not before_state.app_package or "launcher" not in before_state.app_package.lower():
            return False
        target = StepwiseAgentRunner._find_element(before_state, action.target_id)
        return bool(target and target.clickable and target.text)

    @staticmethod
    def _find_element(state: UIState, target_id: str | None):
        if not target_id:
            return None
        for element in state.elements:
            if element.id == target_id:
                return element
        return None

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
        repeated_click_threshold = 5
        recent_clicks = [
            record
            for record in history[-(repeated_click_threshold + 1):]
            if record.get("action", {}).get("action") == "click" and record.get("result", {}).get("executed")
        ]
        if len(recent_clicks) < repeated_click_threshold:
            return False
        points = []
        for record in recent_clicks[-repeated_click_threshold:]:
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
