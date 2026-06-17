"""Coverage for the revisited_screen signal: a screen_id flip should not be
trusted as real forward progress (page_transition) once that exact screen
has already been observed earlier in the run -- this is what protects
against flickering/auto-refreshing surfaces that toggle screen_id without
any real navigation happening (see the Huya search-results loop case)."""

from __future__ import annotations

from mobile_agent.agent.runner import StepwiseAgentRunner
from mobile_agent.core.schema import ActionType, AgentAction, ExecutionResult, UIElement, UIState
from mobile_agent.verification.verifier import Verifier


def state(screen_id: str, text: str) -> UIState:
    return UIState(screen_id=screen_id, elements=[UIElement(id="e1", text=text, role="text")])


def test_first_occurrence_of_a_screen_is_page_transition():
    verifier = Verifier()
    action = AgentAction(action=ActionType.CLICK, target_id="e1")
    result = ExecutionResult(True, action, "executed", "clicked", executed=True)

    verification = verifier.verify(state("a", "1"), state("b", "2"), action, result, seen_screen_ids=set())

    assert verification.status == "page_transition"


def test_screen_already_seen_is_flagged_as_revisited_not_progress():
    verifier = Verifier()
    action = AgentAction(action=ActionType.CLICK, target_id="e1")
    result = ExecutionResult(True, action, "executed", "clicked", executed=True)

    verification = verifier.verify(
        state("a", "1"), state("b", "2"), action, result, seen_screen_ids={"a", "b"}
    )

    assert verification.status == "revisited_screen"
    assert verification.success is True


def test_activity_change_always_wins_even_if_screen_id_seen_before():
    verifier = Verifier()
    action = AgentAction(action=ActionType.CLICK, target_id="e1")
    result = ExecutionResult(True, action, "executed", "clicked", executed=True)

    before = state("a", "1")
    before.activity = "com.app/.Old"
    after = state("b", "2")
    after.activity = "com.app/.New"

    verification = verifier.verify(before, after, action, result, seen_screen_ids={"a", "b"})

    assert verification.status == "page_transition"


def test_seen_screen_ids_from_history_collects_before_and_after_ids():
    history = [
        {
            "screen_id": "a",
            "verification": {"diff": {"after_screen_id": "b"}},
        },
        {
            "screen_id": "b",
            "verification": {"diff": {"after_screen_id": "a"}},
        },
    ]

    assert StepwiseAgentRunner._seen_screen_ids_from_history(history) == {"a", "b"}


def test_no_progress_guard_treats_revisited_screen_like_no_change():
    history = [
        {"verification": {"status": "revisited_screen"}},
        {"verification": {"status": "revisited_screen"}},
    ]

    assert StepwiseAgentRunner._should_abort_for_no_progress(None, history) is True
