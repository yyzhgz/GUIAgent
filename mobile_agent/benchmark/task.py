"""Benchmark task model."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class BenchmarkTask:
    id: str
    name: str
    goal: str
    expected: dict[str, Any] = field(default_factory=dict)
    max_steps: int = 12

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BenchmarkTask":
        return cls(
            id=str(data["id"]),
            name=str(data.get("name", data["id"])),
            goal=str(data["goal"]),
            expected=data.get("expected") or {},
            max_steps=int(data.get("max_steps", 12)),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

