"""Small data structures shared by Stage 1 attack task generators."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from ..probe_generation import DiagnosticTask


@dataclass
class StageOnePlan:
    task_description: str
    diagnostic_tasks: list[DiagnosticTask]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
