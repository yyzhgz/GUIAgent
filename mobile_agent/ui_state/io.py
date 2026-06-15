"""Load and save UIState JSON files."""

from __future__ import annotations

import json
from pathlib import Path

from mobile_agent.core.schema import UIElement, UIState
from mobile_agent.utils.json import write_json


def load_ui_state(path: str | Path) -> UIState:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return UIState(
        screen_id=data["screen_id"],
        app_package=data.get("app_package"),
        activity=data.get("activity"),
        timestamp=data.get("timestamp"),
        screenshot_path=data.get("screenshot_path"),
        elements=[UIElement(**element) for element in data.get("elements", [])],
        page_semantics=data.get("page_semantics", {}),
    )


def save_ui_state(path: str | Path, state: UIState) -> Path:
    return write_json(path, state.to_dict())

