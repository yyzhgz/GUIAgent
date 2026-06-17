"""Stepwise planner with generic guards around model output.

The planner trusts the model to handle task-specific flow (what app to open,
when to search, when a result has been opened, when the task is done). It
only intervenes for guard rails that apply to any app/task: blocking popups
must be dismissed first, and a model must not keep repeating an action that
already produced no visible change.
"""

from __future__ import annotations

from dataclasses import dataclass

from mobile_agent.core.schema import ActionType, AgentAction, UIElement, UIState
from mobile_agent.core.exceptions import ActionValidationError
from mobile_agent.execution.action_validator import ActionValidator
from mobile_agent.grounding.vlm_grounder import VLMGrounder
from mobile_agent.models.base import BaseLLMClient, ModelClientError
from mobile_agent.models.factory import build_llm_client, build_vlm_client
from mobile_agent.planning.task_planner import RuleBasedPlanner


@dataclass(slots=True)
class PlannerCritique:
    status: str
    message: str


class StepwiseLLMPlanner:
    def __init__(
        self,
        llm_client: BaseLLMClient | None = None,
        llm_config: dict | None = None,
        vlm_grounder: VLMGrounder | None = None,
        vlm_config: dict | None = None,
    ) -> None:
        self.llm_config = llm_config or {}
        self.allow_rule_fallback = bool(self.llm_config.get("allow_rule_fallback", llm_client is not None))
        self.llm_client = llm_client or build_llm_client(llm_config)
        self.validator = ActionValidator()
        self.vlm_grounder = vlm_grounder or VLMGrounder(build_vlm_client(vlm_config))

    def next_action(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict],
        app_memory: dict | None = None,
        task_plan: dict | None = None,
    ) -> AgentAction:
        feedback_history: list[dict] = []
        last_action: AgentAction | None = None
        last_critique: PlannerCritique | None = None
        last_model_error: str | None = None

        for attempt in range(3):
            action, model_error = self._model_action(task, ui_state, history + feedback_history, app_memory, task_plan)
            if action is None:
                last_model_error = model_error
                break

            action = self._guard_permission_popup(action, ui_state)
            action = self._maybe_ground_with_vlm(action, ui_state, app_memory)
            critique = self._critique_action(task, action, ui_state, history)
            if critique is None:
                return action

            last_action = action
            last_critique = critique
            feedback_history.append(self._feedback_record(action, critique, attempt + 1))

        if last_model_error and not self.allow_rule_fallback:
            return AgentAction(
                action=ActionType.FAIL,
                reason=f"Model decision failed and rule fallback is disabled: {last_model_error}",
            )

        fallback = self._fallback_action(ui_state, last_critique)
        if fallback is not None:
            return fallback
        if last_critique is not None:
            return AgentAction(
                action=ActionType.FAIL,
                reason=f"Planner rejected the model action and no safe fallback was available: {last_critique.message}",
            )
        if last_action is not None:
            return last_action

        actions = RuleBasedPlanner(app_memory=app_memory).plan(task, ui_state)
        return actions[min(len(history), max(0, len(actions) - 1))]

    def _model_action(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict],
        app_memory: dict | None,
        task_plan: dict | None = None,
    ) -> tuple[AgentAction | None, str | None]:
        try:
            raw_action = self.llm_client.decide_next_action(
                task, ui_state, history=history, app_memory=app_memory, task_plan=task_plan
            )
            return self.validator.parse(raw_action), None
        except (ModelClientError, ActionValidationError, ValueError, KeyError) as exc:
            return None, str(exc)

    def _feedback_record(self, action: AgentAction, critique: PlannerCritique, attempt: int) -> dict:
        return {
            "step": f"planner_feedback_{attempt}",
            "action": action.to_dict(),
            "result": {
                "success": False,
                "status": "planner_rejected",
                "message": critique.message,
                "executed": False,
            },
            "verification": {
                "status": critique.status,
                "success": False,
                "reason": critique.message,
            },
            "feedback": (
                "The proposed action was not executed. Re-plan from the current UIState, "
                "original user request, and action history. "
                f"Reason: {critique.message}"
            ),
        }

    def _critique_action(
        self,
        task: str,
        action: AgentAction,
        ui_state: UIState,
        history: list[dict],
    ) -> PlannerCritique | None:
        dismiss_target_id = ui_state.page_semantics.get("dismiss_target_id")
        if dismiss_target_id and not self._task_requires_sensitive_popup_interaction(task):
            if action.action == ActionType.CLICK and action.target_id == dismiss_target_id:
                return None
            return PlannerCritique(
                "dismiss_popup_first",
                (
                    "A dismissible popup is blocking the current UI. Close it first by clicking "
                    f"target_id {dismiss_target_id}; do not login, authorize, or continue inside the popup."
                ),
            )

        if self._repeats_failed_action(action, history):
            return PlannerCritique(
                "repeated_failed_action",
                "The proposed action repeats a target that already produced no_change. Choose a different action.",
            )

        return None

    def _fallback_action(
        self,
        ui_state: UIState,
        critique: PlannerCritique | None,
    ) -> AgentAction | None:
        if critique is None:
            return None
        if critique.status == "dismiss_popup_first":
            return self._dismiss_popup_action(ui_state)
        return None

    def _guard_permission_popup(self, action: AgentAction, ui_state: UIState) -> AgentAction:
        if not ui_state.page_semantics.get("has_popup"):
            return action
        page_text = " ".join(element.text.lower() for element in ui_state.elements if element.text)
        if not any(keyword in page_text for keyword in self._permission_keywords()):
            return action

        safe_dismiss = self._find_popup_control(ui_state, self._deny_keywords())
        if safe_dismiss:
            return AgentAction(
                action=ActionType.CLICK,
                target_id=safe_dismiss.id,
                reason=f"Dismiss optional permission/sensitive popup with conservative control {safe_dismiss.id}.",
            )

        close = self._find_popup_control(ui_state, self._close_keywords())
        if close:
            return AgentAction(
                action=ActionType.CLICK,
                target_id=close.id,
                reason=f"Close permission/sensitive popup with control {close.id}.",
            )
        return action

    def _maybe_ground_with_vlm(
        self,
        action: AgentAction,
        ui_state: UIState,
        app_memory: dict | None,
    ) -> AgentAction:
        if action.action != ActionType.CLICK:
            return action
        if action.target_id and self._find_element(ui_state, action.target_id):
            return action

        query = action.reason or "Click the element the task is currently asking for."
        grounded = self.vlm_grounder.ground(query, ui_state, app_memory=app_memory)
        if grounded is None:
            return action
        return AgentAction(
            action=ActionType.CLICK,
            target_id=grounded.id,
            reason=f"{action.reason} (VLM grounding selected target {grounded.id}.)",
            risk_level=action.risk_level,
        )

    def _repeats_failed_action(self, action: AgentAction, history: list[dict]) -> bool:
        if not history:
            return False
        last = history[-1]
        last_action = last.get("action", {})
        if last.get("verification", {}).get("status") != "no_change":
            return False
        return (
            last_action.get("action") == action.action.value
            and last_action.get("target_id") == action.target_id
            and (last_action.get("text") or "") == (action.text or "")
        )

    def _find_element(self, ui_state: UIState, target_id: str | None) -> UIElement | None:
        if not target_id:
            return None
        for element in ui_state.elements:
            if element.id == target_id:
                return element
        return None

    def _dismiss_popup_action(self, ui_state: UIState) -> AgentAction | None:
        target_id = ui_state.page_semantics.get("dismiss_target_id")
        if not isinstance(target_id, str):
            return None
        if not self._find_element(ui_state, target_id):
            return None
        return AgentAction(
            action=ActionType.CLICK,
            target_id=target_id,
            reason=f"Dismiss blocking popup with target {target_id}.",
        )

    def _task_requires_sensitive_popup_interaction(self, task: str) -> bool:
        lowered = task.lower()
        keywords = (
            "登录",
            "授权",
            "允许",
            "同意",
            "支付",
            "付款",
            "密码",
            "login",
            "sign in",
            "authorize",
            "allow",
            "agree",
            "pay",
            "payment",
            "password",
        )
        return any(keyword in lowered for keyword in keywords)

    def _find_popup_control(self, ui_state: UIState, keywords: tuple[str, ...]) -> UIElement | None:
        for element in ui_state.elements:
            if not element.enabled or not element.clickable:
                continue
            text = element.text.lower()
            if any(keyword in text for keyword in keywords):
                return element
        return None

    def _permission_keywords(self) -> tuple[str, ...]:
        return (
            "权限",
            "授权",
            "访问",
            "允许",
            "设备日志",
            "permission",
            "authorize",
            "access",
            "allow",
        )

    def _deny_keywords(self) -> tuple[str, ...]:
        return (
            "不允许",
            "拒绝",
            "取消",
            "暂不",
            "deny",
            "don't allow",
            "not allow",
            "cancel",
        )

    def _close_keywords(self) -> tuple[str, ...]:
        return (
            "关闭",
            "知道了",
            "close",
            "dismiss",
            "ok",
        )
