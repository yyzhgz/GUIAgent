"""Planner interfaces."""

from __future__ import annotations

from typing import Protocol

from mobile_agent.core.schema import AgentAction, UIState


class Planner(Protocol):
    def plan(self, task: str, ui_state: UIState) -> list[AgentAction]:
        """Return a structured action sequence for a task."""

