from mobile_agent.core.schema import ActionType, AgentAction, UIElement, UIState, VerificationResult
from mobile_agent.reflection.error_detector import ErrorDetector
from mobile_agent.reflection.recovery_policy import RecoveryPolicy


def test_error_detector_maps_verification_status():
    detector = ErrorDetector()

    assert detector.detect({"status": "no_change"}) == "no_change"
    assert detector.detect({"status": "popup_blocked"}) == "popup_blocked"
    assert detector.detect({"status": "changed"}) is None


def test_recovery_policy_does_not_repeat_no_change_action():
    action = AgentAction(action=ActionType.CLICK, target_id="e1", reason="focus")
    reflection = RecoveryPolicy().reflect(VerificationResult("no_change", False, "unchanged"), action)

    assert reflection.error_type == "no_change"
    assert reflection.should_retry is False
    assert reflection.recovery_action is None


def test_recovery_policy_closes_popup_with_visible_control():
    state = UIState(
        screen_id="popup",
        elements=[
            UIElement(
                id="e9",
                text="取消",
                role="button",
                bbox=[10, 10, 100, 60],
                clickable=True,
                source=["accessibility"],
            )
        ],
        page_semantics={"has_popup": True},
    )
    action = AgentAction(action=ActionType.CLICK, x=10, y=10)
    reflection = RecoveryPolicy().reflect(VerificationResult("popup_blocked", False, "popup"), action, after_state=state)

    assert reflection.error_type == "popup_blocked"
    assert reflection.recovery_action.action == ActionType.CLICK
    assert reflection.recovery_action.target_id == "e9"


def test_recovery_policy_uses_back_for_wrong_page():
    action = AgentAction(action=ActionType.CLICK, x=10, y=10)
    reflection = RecoveryPolicy().reflect(VerificationResult("wrong_page", False, "wrong"), action)

    assert reflection.recovery_action.action == ActionType.BACK


def test_recovery_policy_swipes_for_target_not_found():
    action = AgentAction(action=ActionType.CLICK, target_id="missing")
    reflection = RecoveryPolicy().reflect(VerificationResult("target_not_found", False, "missing"), action)

    assert reflection.recovery_action.action == ActionType.SWIPE
    assert reflection.recovery_action.direction == "up"
