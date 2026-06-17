"""Detect recoverable errors from verification results."""

from __future__ import annotations

from mobile_agent.core.schema import VerificationResult


class ErrorDetector:
    def detect(self, verification: VerificationResult | dict) -> str | None:
        status = verification.status if isinstance(verification, VerificationResult) else verification.get("status")
        if status == "no_change":
            return "no_change"
        if status == "revisited_screen":
            return "revisited_screen"
        if status == "popup_blocked":
            return "popup_blocked"
        if status == "target_not_found":
            return "target_not_found"
        if status == "wrong_page":
            return "wrong_page"
        if status in {"execution_failed", "missing_after_state"}:
            return status
        return None

