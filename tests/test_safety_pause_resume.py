"""End-to-end coverage for the safety_blocked pause/resume flow.

When the safety policy blocks an action, the runner must pause (not fail) so
the caller can ask the user whether to allow it once, deny it (and let the
planner try something else), or abort the task.
"""

from __future__ import annotations

from pathlib import Path

from mobile_agent.core.config import AgentConfig
from mobile_agent.core.schema import ActionType, AgentAction, UIElement, UIState
from mobile_agent.agent.runner import StepwiseAgentRunner
from mobile_agent.utils.json import read_json, write_json


def login_state() -> UIState:
    return UIState(
        screen_id="login_screen",
        app_package="com.example.app",
        elements=[
            UIElement(id="login_btn", text="登录", role="button", bbox=[0, 0, 100, 100], clickable=True),
        ],
    )


def make_runner(tmp_path: Path, monkeypatch, max_steps: int = 3) -> StepwiseAgentRunner:
    config = AgentConfig(adb_path="adb", llm={"enabled": False}, vlm={"enabled": False})
    run_dir = tmp_path / "run"
    runner = StepwiseAgentRunner(task="点击登录按钮", config=config, run_dir=run_dir, max_steps=max_steps)

    def fake_collect(adb, output_dir, state_output):
        write_json(state_output, login_state().to_dict())
        return {"ui_state_path": str(state_output)}

    monkeypatch.setattr("mobile_agent.agent.runner.collect", fake_collect)

    blocked_action = AgentAction(action=ActionType.CLICK, target_id="login_btn", reason="open login")
    runner.planner.next_action = lambda *a, **k: blocked_action
    runner.tap_calls = []
    runner.adb.tap = lambda x, y: runner.tap_calls.append((x, y))
    return runner


def test_safety_block_pauses_instead_of_failing(tmp_path, monkeypatch):
    runner = make_runner(tmp_path, monkeypatch)
    summary = runner.run()

    assert summary["status"] == "awaiting_confirmation"
    assert summary["risk_assessment"]["blocked"] is True
    assert "登录" in summary["risk_assessment"]["matched_keywords"]
    assert runner.pending_path.exists()
    assert runner.tap_calls == []


def test_resume_deny_feeds_planner_and_continues_loop(tmp_path, monkeypatch):
    runner = make_runner(tmp_path, monkeypatch)
    first = runner.run()
    assert first["status"] == "awaiting_confirmation"

    second = runner.resume("deny")

    # The planner keeps proposing the same blocked action, so it pauses again,
    # but the denial must have been recorded in between.
    assert second["status"] == "awaiting_confirmation"
    statuses = [record["status"] for record in second["results"]]
    assert "user_denied_safety" in statuses
    assert statuses.count("safety_blocked") == 2
    assert runner.tap_calls == []


def test_resume_allow_executes_the_pending_action_once(tmp_path, monkeypatch):
    runner = make_runner(tmp_path, monkeypatch)
    first = runner.run()
    assert first["status"] == "awaiting_confirmation"

    second = runner.resume("allow")

    assert runner.tap_calls == [(50, 50)]
    overridden = [r for r in second["results"] if r.get("safety_override")]
    assert len(overridden) == 1
    assert overridden[0]["status"] == "executed"


def test_resume_abort_ends_the_task(tmp_path, monkeypatch):
    runner = make_runner(tmp_path, monkeypatch)
    first = runner.run()
    assert first["status"] == "awaiting_confirmation"
    pending_path = runner.pending_path

    final = runner.resume("abort")

    assert final["status"] == "user_aborted"
    assert final["success"] is False
    assert not pending_path.exists()
