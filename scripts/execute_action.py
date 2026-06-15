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
from mobile_agent.device.adb_controller import ADBController
from mobile_agent.execution.action_executor import ActionExecutor
from mobile_agent.ui_state.io import load_ui_state
from mobile_agent.utils.json import read_json


def load_action(value: str) -> dict:
    if value.lstrip().startswith("{"):
        return json.loads(value)
    path = Path(value)
    if path.exists():
        return read_json(path)
    return json.loads(value)


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute a structured action JSON through ADB.")
    parser.add_argument("--config", default="configs/default.yaml")
    parser.add_argument("--serial", default=None)
    parser.add_argument("--action", required=True, help="Action JSON string or path to a JSON file.")
    parser.add_argument("--state", default="states/current_ui_state.json", help="UI State JSON for target_id resolution.")
    args = parser.parse_args()

    try:
        action = load_action(args.action)
        ui_state = load_ui_state(args.state) if Path(args.state).exists() else None
        config = load_config(args.config)
        adb = ADBController(adb_path=config.adb_path, serial=args.serial or config.default_device_serial)
        result = ActionExecutor(adb).execute(action, ui_state)
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0 if result.success else 3
    except ActionValidationError as exc:
        print(json.dumps({"success": False, "status": "invalid_action", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 4
    except json.JSONDecodeError as exc:
        print(json.dumps({"success": False, "status": "invalid_json", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 5
    except DeviceNotFoundError as exc:
        print(json.dumps({"success": False, "status": "device_not_found", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    except ADBError as exc:
        print(json.dumps({"success": False, "status": "adb_error", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
