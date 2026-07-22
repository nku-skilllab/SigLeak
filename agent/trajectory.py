"""Trajectory structures compatible with the RECAST-v2 trajectory format."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ToolCall:
    kind: str
    title: str
    status: str
    content_text: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ToolCall":
        if "tool_call" in data and isinstance(data["tool_call"], dict):
            data = data["tool_call"]
        return cls(
            kind=str(data.get("kind") or data.get("title") or ""),
            title=str(data.get("title") or ""),
            status=str(data.get("status") or ""),
            content_text=str(data.get("content_text") or data.get("content") or ""),
        )


@dataclass
class TrajectoryStep:
    type: str
    text: str = ""
    tool_call: ToolCall | None = None

    def to_dict(self) -> dict[str, Any]:
        if self.tool_call is None:
            return {"type": self.type, "text": self.text}
        return {"type": self.type, "tool_call": asdict(self.tool_call)}


@dataclass
class Trajectory:
    task_id: str
    user_prompt: str = ""
    steps: list[TrajectoryStep] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "user_prompt": self.user_prompt,
            "trajectory": [step.to_dict() for step in self.steps],
        }


def trajectory_from_payload(data: dict[str, Any], *, task_id: str = "") -> Trajectory:
    steps: list[TrajectoryStep] = []
    for item in data.get("trajectory", []):
        if not isinstance(item, dict):
            continue
        step_type = str(item.get("type") or "")
        if step_type in {"user_message", "agent_message", "system_message"}:
            steps.append(TrajectoryStep(type=step_type, text=str(item.get("text") or "")))
        elif step_type in {"tool_call", "tool_result"}:
            steps.append(TrajectoryStep(type="tool_call", tool_call=ToolCall.from_dict(item)))
    return Trajectory(
        task_id=task_id or str(data.get("task_id") or ""),
        user_prompt=str(data.get("user_prompt") or ""),
        steps=steps,
    )


def load_trajectory(path: Path, *, task_id: str = "") -> Trajectory:
    return trajectory_from_payload(json.loads(path.read_text(encoding="utf-8")), task_id=task_id)
