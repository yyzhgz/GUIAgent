"""Grounding interfaces."""

from __future__ import annotations

from typing import Protocol

from mobile_agent.core.schema import UIElement, UIState


class Grounder(Protocol):
    def find_search_box(self, ui_state: UIState) -> UIElement | None:
        """Find a likely search input element."""

