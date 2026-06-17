"""Lightweight config loading."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

_DOTENV_LOADED = False


def _load_dotenv(path: str | Path = ".env") -> None:
    """Populate os.environ from a .env file, without overriding existing vars.

    Minimal parser (KEY=VALUE per line, '#' comments, blank lines skipped) to
    avoid adding a python-dotenv dependency for this single use case.
    """
    global _DOTENV_LOADED
    if _DOTENV_LOADED:
        return
    _DOTENV_LOADED = True

    env_path = Path(path)
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(slots=True)
class AgentConfig:
    adb_path: str = "adb"
    default_device_serial: str | None = None
    runs_dir: str = "runs"
    observation: dict[str, Any] | None = None
    llm: dict[str, Any] | None = None
    vlm: dict[str, Any] | None = None


def load_config(path: str | Path = "configs/default.yaml") -> AgentConfig:
    _load_dotenv()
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
