# Mobile GUI-State Agent

Mobile GUI-State Agent is a Python MVP for an Android GUI agent that turns device observations into structured UI state and executes constrained actions through ADB.

This repository is being built phase by phase from `CODING_AGENT_TASK.md`. The current implementation covers Phase 1 and Phase 2:

- Project skeleton and configuration files.
- Core schemas for device info, UI elements, UI state, and actions.
- `ADBController` with device inspection, screenshot, tap, input, swipe, back, and XML dump helpers.
- `scripts/inspect_device.py` for checking Android device connectivity.
- `scripts/collect_observation.py` for saving a screenshot/XML/device-info observation bundle.
- uiautomator XML parsing into structured `UIElement` records.
- UI State construction and `states/current_ui_state.json` export.
- Optional OCR extraction and multi-source element fusion.
- Structured action validation and ADB-backed execution.
- Rule-based grounding and planning for search/input/back tasks.
- State-diff verification after each executed action.
- Reflection and recovery actions for common failures.
- Benchmark task registry, runner, metrics, and JSON/Markdown reports.
- Lightweight app exploration and App Memory persistence.
- Pre-execution safety policy for high-risk actions.

## Quick Start

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python scripts/inspect_device.py
python scripts/collect_observation.py --output runs/manual_observation
```

If no Android device or emulator is connected, the scripts exit cleanly and explain the missing dependency instead of crashing.

For more reliable text input, especially Chinese, initialize uiautomator2 once after connecting the phone:

```bash
python -m uiautomator2 init
```

The executor tries text input in this order: `uiautomator2 send_keys` -> `ADBKeyboard` -> clipboard paste -> `adb shell input text`.

When a device is connected, `collect_observation.py` also writes the latest UI State to `states/current_ui_state.json`.
If OCR is available through `pytesseract`, text detected outside the Accessibility Tree is added as `virtual_text` elements.

Execute a manual action:

```bash
python scripts/execute_action.py --action actions/click_example.json
```

Run the rule-based agent:

```bash
python scripts/run_agent.py --task "点击搜索框并输入咖啡"
```

Each run saves `summary.json`, `trajectory.jsonl`, observation files, and the current UI State under `runs/agent_*`.
From Phase 6 onward, every trajectory step includes a `verification` object with statuses such as `no_change`, `page_transition`, `input_success`, `popup_blocked`, and `done`.
From Phase 7 onward, recoverable verification failures also include `reflection` and optional `recovery_result` fields.

Run the benchmark suite:

```bash
python scripts/run_benchmark.py --task-dir tasks
```

Reports are written under `runs/benchmark_*` as `benchmark_report.json` and `benchmark_report.md`.

Explore the current app and save App Memory:

```bash
python scripts/run_agent.py --task "探索当前 App"
```

The memory file is written to `memory/app_memory.json` and reused by the rule-based planner when available.

Interactive mode:

```bash
python scripts/chat_agent.py
```

Use `--dry-run` to test planning without touching the phone:

```bash
python scripts/chat_agent.py --dry-run
```

## Phase Roadmap

1. Phase 1: project skeleton, ADB control, inspection, observation collection.
2. Phase 2: uiautomator XML parsing and UI State generation.
3. Phase 3: OCR and multi-source element fusion.
4. Phase 4: structured action protocol and executor.
5. Phase 5: rule-based grounding and planner.
6. Phase 6: state diff and verifier.
7. Phase 7: reflection and recovery.
8. Phase 8: custom benchmark runner and reports.
9. Phase 9: lightweight exploration and App Memory.
10. Phase 10: safety policy and risk blocking.

## Current Layout

```text
configs/                  Runtime configuration stubs
mobile_agent/core/         Shared schemas, config, exceptions
mobile_agent/device/       ADB and device IO controllers
mobile_agent/observation/  Observation collection interfaces
mobile_agent/utils/        Logging, JSON, time helpers
scripts/                   CLI entry points
tests/                     Minimal unit tests
runs/                      Generated observations and reports
```
