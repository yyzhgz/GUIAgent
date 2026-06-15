"""Action protocol constants."""

from __future__ import annotations

from mobile_agent.core.schema import ActionType


EXECUTABLE_ACTIONS = {
    ActionType.CLICK,
    ActionType.INPUT,
    ActionType.SUBMIT,
    ActionType.SWIPE,
    ActionType.BACK,
    ActionType.HOME,
    ActionType.WAIT,
    ActionType.DONE,
}

TERMINAL_ACTIONS = {ActionType.DONE, ActionType.FAIL}
