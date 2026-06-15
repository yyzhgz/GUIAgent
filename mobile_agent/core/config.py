"""Lightweight config loading."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(slots=True)
class AgentConfig:
    adb_path: str = "adb"
    default_device_serial: str | None = None
    runs_dir: str = "runs"
    observation: dict[str, Any] | None = None
    llm: dict[str, Any] | None = None
    vlm: dict[str, Any] | None = None


def load_config(path: str | Path = "configs/default.yaml") -> AgentConfig:
    config_path = Path(path)
    if not config_path.exists():
        return AgentConfig()

    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    default_path = Path("configs/default.yaml")
    if config_path != default_path and default_path.exists():
        default_data = yaml.safe_load(default_path.read_text(encoding="utf-8")) or {}
        merged = default_data | data
        for key in ("observation", "llm", "vlm"):
            if isinstance(default_data.get(key), dict) and isinstance(data.get(key), dict):
                merged[key] = default_data[key] | data[key]
        data = merged
    return AgentConfig(
        adb_path=data.get("adb_path", "adb"),
        default_device_serial=data.get("default_device_serial"),
        runs_dir=data.get("runs_dir", "runs"),
        observation=data.get("observation"),
        llm=data.get("llm"),
        vlm=data.get("vlm"),
    )
