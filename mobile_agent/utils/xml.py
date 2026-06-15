"""Utilities for Android uiautomator XML dumps."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path


BOUNDS_PATTERN = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")


def parse_xml(source: str | Path) -> ET.Element:
    if isinstance(source, str) and source.lstrip().startswith("<"):
        return ET.fromstring(source)
    path = Path(source)
    if path.exists() and path.is_file():
        return ET.fromstring(path.read_text(encoding="utf-8"))
    return ET.fromstring(str(source))


def parse_bounds(bounds: str | None) -> list[int]:
    if not bounds:
        return [0, 0, 0, 0]
    match = BOUNDS_PATTERN.fullmatch(bounds.strip())
    if not match:
        return [0, 0, 0, 0]
    return [int(value) for value in match.groups()]


def attr_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.lower() == "true"
