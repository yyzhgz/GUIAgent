from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mobile_agent.core.config import load_config
from mobile_agent.core.exceptions import ADBError, DeviceNotFoundError
from mobile_agent.device.adb_controller import ADBController


def default_config() -> str:
    local_config = Path("configs/local_adb.yaml")
    if local_config.exists():
        return str(local_config)
    return "configs/default.yaml"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect Android devices available through ADB.")
    parser.add_argument("--config", default=default_config())
    parser.add_argument("--serial", default=None)
    args = parser.parse_args()

    config = load_config(args.config)
    adb = ADBController(adb_path=config.adb_path, serial=args.serial or config.default_device_serial)

    try:
        devices = adb.list_devices()
        selected = adb.ensure_device()
        result = {
            "adb_available": True,
            "device_available": True,
            "selected_device": selected.to_dict(),
            "devices": [device.to_dict() for device in devices],
            "current_activity": adb.get_current_activity(),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except DeviceNotFoundError as exc:
        result = {
            "adb_available": True,
            "device_available": False,
            "error": str(exc),
            "devices": [device.to_dict() for device in adb.list_devices()],
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2
    except ADBError as exc:
        print(json.dumps({"adb_available": False, "device_available": False, "error": str(exc)}, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
