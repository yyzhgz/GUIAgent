"""Mock model client used when real API keys are unavailable."""

from __future__ import annotations

from typing import Any

from mobile_agent.core.schema import UIElement, UIState
from mobile_agent.models.base import BaseLLMClient
from mobile_agent.planning.task_planner import RuleBasedPlanner


class MockLLMClient(BaseLLMClient):
    def is_available(self) -> bool:
        return True

    def plan_actions(self, task: str, ui_state: UIState, app_memory: dict | None = None) -> list[dict[str, Any]]:
        return [action.to_dict() for action in RuleBasedPlanner(app_memory=app_memory).plan(task, ui_state)]

    def generate_action(self, prompt: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        context = context or {}
        task = context.get("task")
        ui_state_data = context.get("ui_state")
        history = context.get("history") or []
        if task and ui_state_data:
            ui_state = self._ui_state_from_dict(ui_state_data)
            actions = [action.to_dict() for action in RuleBasedPlanner(app_memory=context.get("app_memory")).plan(task, ui_state)]
            executed = len(history)
            if executed < len(actions):
                return actions[executed]
        return {
            "action": "wait",
            "target_id": None,
            "x": None,
            "y": None,
            "text": None,
            "reason": "MockLLMClient fallback action.",
            "risk_level": "low",
        }

    def decide_next_action(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict],
        app_memory: dict | None = None,
        task_plan: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        context = {
            "task": task,
            "ui_state": ui_state.to_dict(),
            "history": history,
            "app_memory": app_memory,
        }
        return self.generate_action("", context=context)

    def reflect(self, context: dict[str, Any]) -> dict[str, Any]:
        return {
            "error_type": context.get("status", "unknown"),
            "reason": "MockLLMClient reflection fallback.",
            "should_retry": False,
            "recovery_action": None,
        }

    def judge_completion(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict[str, Any]],
        task_plan: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "complete": False,
            "reason": "MockLLMClient cannot judge task completion; only rule-based task templates are supported.",
        }

    def decompose_task(self, task: str, ui_state: UIState) -> dict[str, Any]:
        return {"subgoals": [{"goal": task, "done_when": "The task instruction is satisfied."}]}

    def chat(self, message: str, context: dict[str, Any] | None = None) -> str:
        context = context or {}
        clickable = context.get("clickable_elements") or []
        if clickable:
            names = "、".join(element.get("text") or element.get("id", "") for element in clickable[:12])
            return f"我看到这些可点击元素：{names}。"
        return "我可以和你对话，也可以把明确的手机操作任务转换成结构化动作来执行。"

    def _ui_state_from_dict(self, data: dict[str, Any]) -> UIState:
        return UIState(
            screen_id=data["screen_id"],
            app_package=data.get("app_package"),
            activity=data.get("activity"),
            timestamp=data.get("timestamp"),
            screenshot_path=data.get("screenshot_path"),
            elements=[UIElement(**element) for element in data.get("elements", [])],
            page_semantics=data.get("page_semantics", {}),
        )
