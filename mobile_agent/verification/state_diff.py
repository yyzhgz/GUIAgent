"""State-diff utilities for before/after UIState comparisons."""

from __future__ import annotations

from mobile_agent.core.schema import StateDiffResult, UIState


class StateDiff:
    def compare(self, before: UIState, after: UIState) -> StateDiffResult:
        before_texts = self._text_set(before)
        after_texts = self._text_set(after)
        activity_changed = before.activity != after.activity
        screen_changed = before.screen_id != after.screen_id

        return StateDiffResult(
            before_screen_id=before.screen_id,
            after_screen_id=after.screen_id,
            activity_changed=activity_changed,
            screen_changed=screen_changed,
            element_count_delta=len(after.elements) - len(before.elements),
            added_texts=sorted(after_texts - before_texts),
            removed_texts=sorted(before_texts - after_texts),
            popup_before=bool(before.page_semantics.get("has_popup", False)),
            popup_after=bool(after.page_semantics.get("has_popup", False)),
        )

    def is_no_change(self, diff: StateDiffResult) -> bool:
        return (
            not diff.activity_changed
            and not diff.screen_changed
            and diff.element_count_delta == 0
            and not diff.added_texts
            and not diff.removed_texts
            and diff.popup_before == diff.popup_after
        )

    def _text_set(self, state: UIState) -> set[str]:
        return {element.text.strip() for element in state.elements if element.text and element.text.strip()}

