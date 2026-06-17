from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mobile_agent.core.config import load_config
from mobile_agent.core.exceptions import ADBError, ActionValidationError, DeviceNotFoundError
from mobile_agent.agent.runner import StepwiseAgentRunner
from mobile_agent.device.adb_controller import ADBController
from mobile_agent.exploration.explorer import Explorer
from mobile_agent.memory.app_memory_store import AppMemoryStore
from mobile_agent.memory.trajectory_store import TrajectoryStore
from mobile_agent.ui_state.io import load_ui_state
from mobile_agent.utils.json import write_json
from mobile_agent.utils.time import utc_now_iso
from scripts.collect_observation import collect


def default_config() -> str:
    local_config = Path("configs/local_adb.yaml")
    if local_config.exists():
        return str(local_config)
    return "configs/default.yaml"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Run the mobile GUI agent.")
    parser.add_argument("--task", required=True, help="Natural-language task, for example: 点击搜索框并输入咖啡")
    parser.add_argument("--config", default=default_config())
    parser.add_argument("--serial", default=None)
    parser.add_argument("--run-dir", default=None)
    parser.add_argument("--app-memory", default="memory/app_memory.json")
    parser.add_argument("--dry-run", action="store_true", help="Plan and save trajectory without sending ADB input.")
    parser.add_argument("--max-steps", type=int, default=10)
    parser.add_argument(
        "--resume-from",
        default=None,
        help="Run directory containing a pending_confirmation.json to resume (after a safety_blocked pause).",
    )
    parser.add_argument(
        "--decision",
        choices=["allow", "deny", "abort"],
        default=None,
        help="Required with --resume-from: allow the pending action once, deny it, or abort the task.",
    )
    args = parser.parse_args()

    if args.resume_from:
        if not args.decision:
            parser.error("--decision is required when using --resume-from.")
        run_dir = Path(args.resume_from)
        config = load_config(args.config)
        runner = StepwiseAgentRunner(
            task=args.task,
            config=config,
            run_dir=run_dir,
            app_memory=None,
            dry_run=args.dry_run,
            max_steps=args.max_steps,
        )
        try:
            summary = runner.resume(args.decision)
        except ValueError as exc:
            print(json.dumps({"success": False, "status": "resume_failed", "error": str(exc), "run_dir": str(run_dir)}, ensure_ascii=False, indent=2))
            return 4
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if summary.get("status") == "awaiting_confirmation":
            return 5
        return 0 if summary.get("success") else 3

    run_dir = Path(args.run_dir) if args.run_dir else Path("runs") / f"agent_{utc_now_iso().replace(':', '-').replace('.', '-')}"
    observation_dir = run_dir / "observation"
    state_output = run_dir / "current_ui_state.json"
    trajectory = TrajectoryStore(run_dir)

    config = load_config(args.config)
    adb = ADBController(adb_path=config.adb_path, serial=args.serial or config.default_device_serial)

    try:
        metadata = collect(adb, observation_dir, state_output)
        if not metadata.get("ui_state_path") or not state_output.exists():
            error = metadata.get("ui_state_error") or metadata.get("uiautomator_xml_error") or "Initial UIState file was not created."
            summary = {
                "task": args.task,
                "run_dir": str(run_dir),
                "success": False,
                "status": "observation_failed",
                "stop_reason": "observation_failed",
                "error": error,
                "observation": metadata,
                "planned_steps": 0,
                "executed_steps": 0,
                "trajectory_path": str(trajectory.path),
                "results": [],
                "verifications": [],
                "reflections": [],
            }
            write_json(run_dir / "summary.json", summary)
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 3
        initial_ui_state = load_ui_state(state_output)

        app_memory_store = AppMemoryStore(args.app_memory)
        if "探索" in args.task or "explore" in args.task.lower():
            app_memory = Explorer().explore(initial_ui_state)
            memory_path = app_memory_store.save(app_memory)
            summary = {
                "task": args.task,
                "run_dir": str(run_dir),
                "observation": metadata,
                "app_memory_path": str(memory_path),
                "app_memory": app_memory,
                "planned_steps": 0,
                "executed_steps": 0,
                "trajectory_path": str(trajectory.path),
                "results": [],
                "verifications": [],
                "reflections": [],
            }
            write_json(run_dir / "summary.json", summary)
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 0

        app_memory = app_memory_store.load()
        summary = StepwiseAgentRunner(
            task=args.task,
            config=config,
            run_dir=run_dir,
            app_memory=app_memory,
            dry_run=args.dry_run,
            max_steps=args.max_steps,
        ).run()
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if summary.get("status") == "awaiting_confirmation":
            return 5
        return 0 if summary.get("success") else 3
    except ActionValidationError as exc:
        print(json.dumps({"success": False, "status": "invalid_action", "error": str(exc), "run_dir": str(run_dir)}, ensure_ascii=False, indent=2))
        return 4
    except DeviceNotFoundError as exc:
        print(json.dumps({"success": False, "status": "device_not_found", "error": str(exc), "run_dir": str(run_dir)}, ensure_ascii=False, indent=2))
        return 2
    except ADBError as exc:
        print(json.dumps({"success": False, "status": "adb_error", "error": str(exc), "run_dir": str(run_dir)}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
