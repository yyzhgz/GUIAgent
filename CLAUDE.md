# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Mobile GUI-State Agent: a Python MVP for an Android GUI agent that turns device
observations (screenshot + uiautomator XML + OCR) into a structured UI State, grounds
natural-language goals to UI elements, and executes constrained actions through ADB. The
full spec (in Chinese) lives in `CODING_AGENT_TASK.md` and is being implemented phase by
phase — see "Phase Roadmap" in `README.md` and section 9 of `CODING_AGENT_TASK.md` for what
each phase is meant to deliver. `docs/architecture.md` describes the runtime loop
(observe -> build UI State -> ground -> act -> verify -> reflect -> record trajectory).

## Commands

```bash
python -m venv .venv && .\.venv\Scripts\activate
pip install -r requirements.txt

# Device sanity checks (exit cleanly with an explanation if no device/adb is present)
python scripts/inspect_device.py
python scripts/collect_observation.py --output runs/manual_observation

# Run a single manual action
python scripts/execute_action.py --action actions/click_example.json

# Run the rule-based agent on a natural-language task
python scripts/run_agent.py --task "点击搜索框并输入咖啡" --max-steps 8
python scripts/run_agent.py --task "探索当前 App"   # exploration mode, writes memory/app_memory.json

# Interactive chat-style driver
python scripts/chat_agent.py
python scripts/chat_agent.py --dry-run   # plan only, no ADB calls

# Benchmark suite (YAML tasks under tasks/) -> runs/benchmark_*/benchmark_report.{json,md}
python scripts/run_benchmark.py --task-dir tasks

# Tests
pytest                                   # full suite
pytest tests/test_state_diff.py          # single file
pytest tests/test_state_diff.py::test_name -v   # single test
```

There is no lint/format command configured in this repo (no pyproject/ruff/black config) — match
existing style rather than introducing a new tool.

Optional config: `uiautomator2 init` improves Chinese text input reliability. The text input
executor falls back through `uiautomator2 send_keys` -> `ADBKeyboard` -> clipboard paste ->
`adb shell input text`, in that order.

## Configuration

- `configs/default.yaml` is the base config; `configs/local_adb.yaml` (gitignored) overlays it
  for machine-specific device settings — `load_config()` in `mobile_agent/core/config.py` does a
  shallow merge of `observation`/`llm`/`vlm` dict keys, base values elsewhere.
- LLM/VLM API keys must come from environment variables (`DEEPSEEK_API_KEY`, `QWEN_API_KEY` —
  see `.env.example`), never written as literal values into any tracked YAML. `api_key_env` in
  `configs/*.yaml` should hold the *name* of an env var, not a key itself.
- When `llm.enabled: false` or no API key is resolvable and `fallback_to_mock: true`,
  `mobile_agent/models/factory.py` returns `MockLLMClient` so the agent stays runnable without
  any credentials.
- `configs/safety.yaml` holds the blocked-keyword list used by the safety policy.

## Architecture

The codebase is organized as a pipeline under `mobile_agent/`, with each stage in its own
package. Reading code in this repo usually means following data through several of these in
sequence:

1. **`device/`** — `ADBController` wraps adb (devices, screenshot, tap, swipe, back, XML dump,
   text input); `input_controller.py` and `screen_capture.py` are thin helpers around it.
2. **`observation/`** — collects raw signals: `screenshot_observer.py`, `accessibility_observer.py`
   (uiautomator XML), `activity_observer.py` (current package/activity), `ocr_observer.py`
   (optional, via pytesseract). `observer.py` composes these into one observation bundle.
3. **`ui_state/`** — turns raw observation into the canonical `UIState` (see
   `docs/ui_state_schema.md`): `builder.py` assembles it, `element_fusion.py` merges
   Accessibility Tree elements with OCR detections (OCR-only text becomes
   `role: "virtual_text"`), `role_classifier.py` infers element roles, `page_semantics.py`
   detects page type/popups, `screen_signature.py` fingerprints a screen for state-diffing,
   `io.py` reads/writes `states/current_ui_state.json`.
4. **`grounding/`** — resolves a natural-language target to a concrete element/coordinate.
   `rule_grounder.py` is the current (non-LLM) implementation; `base.py` defines the interface
   future VLM/LLM grounders would implement.
5. **`planning/`** — turns a task string + UI State into the next `AgentAction`.
   `stepwise_planner.py` / `task_planner.py` are rule-based; `llm_planner.py` is the LLM-backed
   path that calls into `models/` and still must emit schema-valid actions.
6. **`models/`** — isolates all external model calls behind `BaseLLMClient`/`BaseVLMClient`
   (`models/base.py`). `DeepSeekClient` is the real LLM client, `QwenVLClient` is a VLM
   placeholder (`vlm.enabled: false` by default), `MockLLMClient` keeps everything runnable
   without API keys. `factory.py` picks the client based on config + key availability. Models
   only ever return structured JSON actions (see `docs/action_protocol.md`) — they never call
   ADB directly; everything still passes through validation, safety, and the executor.
7. **`execution/`** — `action_validator.py` checks an action against the action schema/space
   before anything runs; `action_executor.py` is the only place that turns a validated
   `AgentAction` into ADB calls, and it runs the safety check (`safety/`) first.
8. **`safety/`** — `risk_detector.py` flags high-risk text/targets (payment, login, delete,
   password, etc. — keywords in `configs/safety.yaml`); `safety_policy.py` is consulted by the
   executor pre-execution and returns `status: "safety_blocked"` instead of touching the device.
9. **`verification/`** — after every non-terminal action, `state_diff.py` compares before/after
   `UIState`, and `verifier.py` classifies the result (`no_change`, `page_transition`,
   `input_success`, `popup_blocked`, `changed`, `execution_failed`, `done`).
10. **`reflection/`** — when verification reports a recoverable failure, `error_detector.py`
    classifies it and `recovery_policy.py` maps it to a recovery action (retry on `no_change`,
    close/back on `popup_blocked`, swipe on `target_not_found`, back on `wrong_page`).
11. **`exploration/`** — `explorer.py` drives lightweight autonomous exploration of the current
    app (search entry points, tabs, popups) and persists findings via `memory/app_memory_store.py`
    into `memory/app_memory.json`, which the planner can read back for context.
12. **`benchmark/`** — `task.py`/`registry.py` load YAML task definitions from `tasks/`,
    `runner.py` executes them through the same agent loop, `metrics.py` computes Task Success
    Rate / Step Count / Invalid Action Rate / Grounding Accuracy / Recovery Success Rate /
    Safety Block Rate, `report.py` writes `benchmark_report.json` + `.md`.
13. **`agent/runner.py`** (`StepwiseAgentRunner`) is the orchestrator tying all of the above into
    one step loop: observe -> ground/plan -> validate -> safety-check -> execute -> re-observe
    -> verify -> reflect -> persist trajectory step. Both `scripts/run_agent.py` and
    `scripts/chat_agent.py` drive this runner.

Each run writes everything under `runs/<run_id>/`: `summary.json`, `trajectory.jsonl` (one JSON
record per step with `before_state`, `action`, `after_state`, `verification`, and — from Phase 7
— `reflection`/`recovery_result`), observation files, and the latest `UIState`.
`memory/trajectory_store.py` owns this layout.

`mobile_agent/core/` holds shared building blocks used across all of the above:
`schema.py` (pydantic/dataclass models — `UIElement`, `UIState`, `AgentAction`, `ExecutionResult`,
`ActionType`), `config.py` (`AgentConfig` / `load_config`), `exceptions.py`
(`ADBError`, `ActionValidationError`, `DeviceNotFoundError`, etc., used so failures are logged
rather than crashing the runner).

## Conventions from the project spec

- Core data structures must be pydantic models or dataclasses, not bare dicts.
- Keep modules single-purpose — don't fold multiple pipeline stages into one file.
- Any new model/API integration must go behind a `Base*Client` interface in `mobile_agent/models/`
  with a mock counterpart, so the agent stays runnable without credentials.
- Every `AgentAction` must carry a `reason`; every trajectory step must record
  `before_state` + `action` + `after_state` + `verification`.
- Don't let device/API failures crash the process — catch and record them (see
  `mobile_agent/core/exceptions.py`) so a run still produces a trajectory/summary.
- New benchmark coverage should be added as a YAML file under `tasks/`, not hardcoded into the
  runner.
