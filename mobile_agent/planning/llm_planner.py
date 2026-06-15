"""LLM-backed planner with safe structured-action parsing."""

from __future__ import annotations

import re

from mobile_agent.core.schema import ActionType, AgentAction, UIState
from mobile_agent.execution.action_validator import ActionValidator
from mobile_agent.models.base import BaseLLMClient, ModelClientError
from mobile_agent.models.factory import build_llm_client
from mobile_agent.planning.task_planner import RuleBasedPlanner


class LLMPlanner:
    def __init__(
        self,
        llm_client: BaseLLMClient | None = None,
        llm_config: dict | None = None,
        fallback_planner: RuleBasedPlanner | None = None,
    ) -> None:
        self.llm_client = llm_client or build_llm_client(llm_config)
        self.fallback_planner = fallback_planner
        self.validator = ActionValidator()

    def plan(self, task: str, ui_state: UIState, app_memory: dict | None = None) -> list[AgentAction]:
        try:
            action_dicts = self.llm_client.plan_actions(task, ui_state, app_memory=app_memory)
            actions = [self.validator.parse(action_dict) for action_dict in action_dicts]
            return self._postprocess_actions(task, actions)
        except (ModelClientError, ValueError, KeyError):
            if self.fallback_planner:
                return self.fallback_planner.plan(task, ui_state)
            return RuleBasedPlanner(app_memory=app_memory).plan(task, ui_state)

    def _postprocess_actions(self, task: str, actions: list[AgentAction]) -> list[AgentAction]:
        if not actions:
            return actions
        if actions[-1].action == ActionType.FAIL:
            return actions

        query = self._extract_search_query(task)
        if query and not any(action.action == ActionType.INPUT and action.text for action in actions):
            input_action = AgentAction(
                action=ActionType.INPUT,
                text=query,
                reason=f"Input required search query: {query}",
            )
            insert_at = self._first_click_index(actions)
            if insert_at is None:
                actions.append(input_action)
            else:
                actions.insert(insert_at + 1, input_action)

        if actions[-1].action not in {ActionType.DONE, ActionType.FAIL}:
            actions.append(AgentAction(action=ActionType.DONE, reason="Model action plan completed."))
        return actions

    def _first_click_index(self, actions: list[AgentAction]) -> int | None:
        for index, action in enumerate(actions):
            if action.action == ActionType.CLICK:
                return index
        return None

    def _extract_search_query(self, task: str) -> str | None:
        input_patterns = [
            r"(?:输入|type)\s*[\"“']?(.+?)[\"”']?$",
            r"search\s+for\s+[\"“']?(.+?)[\"”']?$",
        ]
        for pattern in input_patterns:
            match = re.search(pattern, task, re.IGNORECASE)
            if match:
                return self._clean_query(match.group(1))

        direct_patterns = [
            r"^(?:帮我)?(?:搜索|搜一下|搜|查找|查询)\s*[\"“']?(.+?)[\"”']?$",
            r"(?:帮我)?(?:搜索|查找|查询)(?:一下)?\s*[\"“']?(.+?)[\"”']?$",
        ]
        for pattern in direct_patterns:
            match = re.search(pattern, task, re.IGNORECASE)
            if match:
                return self._clean_query(match.group(1))
        return None

    def _clean_query(self, query: str) -> str:
        return query.strip(" \t\r\n。.!！?？\"'“”")
