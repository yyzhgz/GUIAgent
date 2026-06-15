"""Base observation interfaces."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class Observer(Protocol):
    def collect(self, output_dir: str | Path) -> dict:
        """Collect an observation and return metadata."""

