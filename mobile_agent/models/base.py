"""Model client interfaces.

Model clients may propose actions, but they never execute device operations.
Every model output must be parsed as structured JSON and passed through the
normal validator, safety policy, and executor.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from mobile_agent.core.schema import UIState


class ModelClientError(Exception):
    """Base model-client error."""


class ModelUnavailableError(ModelClientError):
    """Raised when a configured model is unavailable."""


class ModelOutputError(ModelClientError):
    """Raised when a model response cannot be parsed into action JSON."""


class BaseLLMClient(ABC):
    @abstractmethod
    def is_available(self) -> bool:
        """Return whether this client can call its backing model."""

    @abstractmethod
    def plan_actions(self, task: str, ui_state: UIState, app_memory: dict | None = None) -> list[dict[str, Any]]:
        """Return a list of structured action JSON objects."""

    @abstractmethod
    def generate_action(self, prompt: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return one structured action JSON object."""

    def decide_next_action(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict[str, Any]],
        app_memory: dict | None = None,
        task_plan: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return the next structured action JSON object for an agent loop."""
        context = {
            "task": task,
            "ui_state": ui_state.to_dict(),
            "history": history,
            "app_memory": app_memory or {},
            "task_plan": task_plan or {},
        }
        return self.generate_action("Decide the next Android GUI action.", context)

    @abstractmethod
    def reflect(self, context: dict[str, Any]) -> dict[str, Any]:
        """Return structured reflection JSON."""

    @abstractmethod
    def chat(self, message: str, context: dict[str, Any] | None = None) -> str:
        """Return a natural-language assistant response."""

    @abstractmethod
    def judge_completion(
        self,
        task: str,
        ui_state: UIState,
        history: list[dict[str, Any]],
        task_plan: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return {"complete": bool, "reason": str} judging whether the task is finished.

        Used as a general fallback when no task-template rule recognizes the task,
        so task completion is not limited to a fixed set of hardcoded task patterns.
        """

    @abstractmethod
    def decompose_task(self, task: str, ui_state: UIState) -> dict[str, Any]:
        """Return {"subgoals": [{"goal": str, "done_when": str}, ...]}.

        Called once at the start of a run so the model maintains its own
        progress tracking (what stage of the task it is at, what "done"
        means for each stage) instead of a hand-written, task-template-specific
        state machine in Python.
        """


class BaseVLMClient(ABC):
    @abstractmethod
    def is_available(self) -> bool:
        """Return whether this client can call its backing VLM."""

    @abstractmethod
    def ground(
        self,
        task: str,
        screenshot_path: str,
        ui_state: UIState | None = None,
        app_memory: dict | None = None,
    ) -> dict[str, Any]:
        """Return structured grounding JSON, not executable device commands."""
