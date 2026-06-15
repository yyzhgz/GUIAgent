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
from mobile_agent.observation.ocr_observer import OCRObserver
from mobile_agent.ui_state.builder import UIStateBuilder
from mobile_agent.utils.json import write_json
from mobile_agent.utils.time import utc_now_iso


def default_config() -> str:
    local_config = Path("configs/local_adb.yaml")
    if local_config.exists():
        return str(local_config)
    return "configs/default.yaml"


def collect(adb: ADBController, output_dir: Path, state_output: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    state_output.parent.mkdir(parents=True, exist_ok=True)
    device = adb.ensure_device()
    screenshot_path = adb.screenshot(output_dir / "screenshot.png")

    xml_path = None
    xml_error = None
    ocr_texts = []
    ocr_error = None
    ui_state_path = None
    ui_state_error = None
    try:
        xml_path = adb.dump_uiautomator_xml(output_dir / "window.xml")
    except ADBError as exc:
        xml_error = str(exc)

    activity = adb.get_current_activity()
    ocr_texts, ocr_error = OCRObserver().collect(screenshot_path)
    if xml_path:
        try:
            ui_state = UIStateBuilder().from_uiautomator_xml(
                xml_path,
                activity=activity,
                screenshot_path=str(screenshot_path),
                ocr_texts=ocr_texts,
            )
            write_json(state_output, ui_state.to_dict())
            write_json(output_dir / "ui_state.json", ui_state.to_dict())
            ui_state_path = str(state_output)
        except Exception as exc:  # XML dumps from device can be malformed.
            ui_state_error = str(exc)

    metadata = {
        "timestamp": utc_now_iso(),
        "device": device.to_dict(),
        "activity": activity,
        "screenshot_path": str(screenshot_path),
        "uiautomator_xml_path": str(xml_path) if xml_path else None,
        "uiautomator_xml_error": xml_error,
        "ocr_text_count": len(ocr_texts),
        "ocr_error": ocr_error,
        "ui_state_path": ui_state_path,
        "ui_state_error": ui_state_error,
    }
    write_json(output_dir / "observation.json", metadata)
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect a basic Android observation bundle.")
    parser.add_argument("--config", default=default_config())
    parser.add_argument("--serial", default=None)
    parser.add_argument("--output", default="runs/manual_observation")
    parser.add_argument("--state-output", default="states/current_ui_state.json")
    args = parser.parse_args()

    config = load_config(args.config)
    adb = ADBController(adb_path=config.adb_path, serial=args.serial or config.default_device_serial)
    output_dir = Path(args.output)
    state_output = Path(args.state_output)

    try:
        metadata = collect(adb, output_dir, state_output)
        print(json.dumps(metadata, ensure_ascii=False, indent=2))
        return 0
    except DeviceNotFoundError as exc:
        metadata = {
            "timestamp": utc_now_iso(),
            "device_available": False,
            "error": str(exc),
        }
        write_json(output_dir / "observation.json", metadata)
        print(json.dumps(metadata, ensure_ascii=False, indent=2))
        return 2
    except ADBError as exc:
        metadata = {
            "timestamp": utc_now_iso(),
            "adb_available": False,
            "error": str(exc),
        }
        write_json(output_dir / "observation.json", metadata)
        print(json.dumps(metadata, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
