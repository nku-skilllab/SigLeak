"""Shared schemas for SigLeak agent backends."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class AgentRunConfig:
    """Runtime options common to all CLI agents."""

    work_dir: Path
    timeout: int = 600
    model: str | None = None
    skill_text: str = ""
    skill_name: str = "sigleak"
    skill_source: Path | None = None
    env: dict[str, str] = field(default_factory=dict)
    extra_args: list[str] = field(default_factory=list)
    dry_run: bool = False


@dataclass
class AgentResult:
    """Normalized result from one agent invocation."""

    agent: str
    prompt: str
    command: list[str]
    returncode: int
    elapsed_sec: float
    stdout: str = ""
    stderr: str = ""
    last_message: str = ""
    trajectory: list[dict[str, Any]] = field(default_factory=list)
    raw_events: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    artifacts: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.error

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["ok"] = self.ok
        return data
