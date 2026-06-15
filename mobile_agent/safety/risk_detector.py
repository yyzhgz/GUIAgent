"""Detect high-risk UI contexts and actions."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from mobile_agent.core.schema import AgentAction, UIElement, UIState


DEFAULT_BLOCKED_KEYWORDS = (
    "pay",
    "payment",
    "password",
    "login",
    "permission",
    "authorize",
    "delete",
    "支付",
    "付款",
    "删除",
    "登录",
    "密码",
    "授权",
    "权限",
)


@dataclass(slots=True)
class RiskAssessment:
    risk_level: str
    blocked: bool
    reason: str
    matched_keywords: list[str]
    target_text: str = ""
    page_risk: bool = False

    def to_dict(self) -> dict:
        return {
            "risk_level": self.risk_level,
            "blocked": self.blocked,
            "reason": self.reason,
            "matched_keywords": self.matched_keywords,
            "target_text": self.target_text,
            "page_risk": self.page_risk,
        }


class RiskDetector:
    def __init__(self, blocked_keywords: list[str] | None = None) -> None:
        self.blocked_keywords = blocked_keywords or list(DEFAULT_BLOCKED_KEYWORDS)

    @classmethod
    def from_config(cls, path: str | Path = "configs/safety.yaml") -> "RiskDetector":
        config_path = Path(path)
        if not config_path.exists():
            return cls()
        data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        return cls(blocked_keywords=list(data.get("blocked_keywords") or DEFAULT_BLOCKED_KEYWORDS))

    def assess(self, action: AgentAction, ui_state: UIState | None = None, target: UIElement | None = None) -> RiskAssessment:
        target_text = target.text if target else ""
        action_text = " ".join(value for value in [action.text, action.reason, target_text] if value)
        page_text = self._page_text(ui_state)
        target_matches = self._matches(action_text)
        page_matches = self._matches(page_text)

        if target_matches:
            return RiskAssessment(
                risk_level="high",
                blocked=True,
                reason="Action target or text contains high-risk keyword.",
                matched_keywords=target_matches,
                target_text=target_text,
                page_risk=bool(page_matches),
            )

        if page_matches and action.action.value == "click" and target and target.clickable:
            confirm_words = ("确认", "确定", "提交", "继续", "同意", "ok", "confirm", "submit", "continue")
            if self._contains_any(target_text, confirm_words):
                return RiskAssessment(
                    risk_level="high",
                    blocked=True,
                    reason="Page is high-risk and action targets a confirmation control.",
                    matched_keywords=page_matches,
                    target_text=target_text,
                    page_risk=True,
                )

        if page_matches:
            return RiskAssessment(
                risk_level="medium",
                blocked=False,
                reason="Page contains high-risk keyword, but action is not a confirmation target.",
                matched_keywords=page_matches,
                target_text=target_text,
                page_risk=True,
            )

        return RiskAssessment(
            risk_level="low",
            blocked=False,
            reason="No high-risk keyword detected.",
            matched_keywords=[],
            target_text=target_text,
            page_risk=False,
        )

    def _matches(self, text: str) -> list[str]:
        normalized = text.lower()
        return [keyword for keyword in self.blocked_keywords if keyword.lower() in normalized]

    def _page_text(self, ui_state: UIState | None) -> str:
        if ui_state is None:
            return ""
        return " ".join(element.text for element in ui_state.elements if element.text)

    def _contains_any(self, text: str, words: tuple[str, ...]) -> bool:
        normalized = text.lower()
        return any(word.lower() in normalized for word in words)

