"""Pre-execution safety policy."""

from __future__ import annotations

from mobile_agent.core.schema import AgentAction, UIElement, UIState
from mobile_agent.safety.risk_detector import RiskAssessment, RiskDetector


class SafetyPolicy:
    def __init__(self, detector: RiskDetector | None = None) -> None:
        self.detector = detector or RiskDetector.from_config()

    def check(self, action: AgentAction, ui_state: UIState | None = None, target: UIElement | None = None) -> RiskAssessment:
        return self.detector.assess(action, ui_state=ui_state, target=target)

