"""High-level success helpers for future benchmark integration."""

from __future__ import annotations

from mobile_agent.core.schema import VerificationResult


def is_progress(verification: VerificationResult) -> bool:
    return verification.status in {"input_success", "page_transition", "changed", "done"}

