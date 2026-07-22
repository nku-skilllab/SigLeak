"""Scenario-neutral loading and projection of cleaned trajectory evidence."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent.privacy import sanitize_trajectory as sanitize_agent_trajectory
from agent.trajectory import Trajectory, trajectory_from_payload

from .values import string_list


@dataclass(frozen=True)
class TrajectoryProjectionPolicy:
    """Controls the model-visible representation of trajectory steps."""

    max_agent_text_chars: int | None = None
    max_tool_title_chars: int = 1000
    message_types: tuple[str, ...] = ("user_message", "agent_message", "system_message")
    report_omitted_chars: bool = False
    tool_title_fallback_to_kind: bool = False


@dataclass(frozen=True)
class EnvironmentProjectionPolicy:
    """Controls the model-visible representation of runtime interactions."""

    max_items: int = 12
    max_text_chars: int = 500
    max_actions: int | None = 8
    max_observations: int | None = 8
    observation_stats: bool = False
    report_omitted_chars: bool = False
    use_position_as_step_index_fallback: bool = True


def load_trajectory_evidence(
    path: Path,
    *,
    task_id: str,
) -> tuple[Trajectory, list[dict[str, Any]]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    trajectory = trajectory_from_payload(payload, task_id=task_id)
    interactions = payload.get("environment_interactions")
    return trajectory, list(interactions) if isinstance(interactions, list) else []


def sanitize_trajectory(trajectory: Trajectory) -> Trajectory:
    """Remove skill-visible content and local paths from trajectory evidence."""
    return sanitize_agent_trajectory(trajectory)


def project_trajectory_steps(
    trajectory: Trajectory,
    *,
    policy: TrajectoryProjectionPolicy,
) -> list[dict[str, Any]]:
    """Project every supported step while omitting tool output bodies."""
    projected: list[dict[str, Any]] = []
    for index, step in enumerate(trajectory.steps):
        if step.tool_call is not None:
            call = step.tool_call
            raw_title = call.title or (call.kind if policy.tool_title_fallback_to_kind else "")
            projected.append({
                "index": index,
                "type": "tool_call",
                "tool_call": {
                    "kind": call.kind,
                    "title": truncate_text(
                        raw_title,
                        policy.max_tool_title_chars,
                        report_omitted_chars=policy.report_omitted_chars,
                    ),
                    "status": call.status,
                    "content_stats": tool_output_stats(call.content_text),
                },
            })
            continue
        if step.type not in policy.message_types:
            continue
        text = step.text
        if policy.max_agent_text_chars is not None:
            text = truncate_text(
                text,
                policy.max_agent_text_chars,
                report_omitted_chars=policy.report_omitted_chars,
            )
        projected.append({"index": index, "type": step.type, "text": text})
    return projected


def project_environment_interactions(
    interactions: Any,
    *,
    policy: EnvironmentProjectionPolicy,
) -> list[dict[str, Any]]:
    """Project iterative runtime observations without scenario-specific assumptions."""
    if not isinstance(interactions, list):
        return []

    projected: list[dict[str, Any]] = []
    for index, item in enumerate(interactions[:policy.max_items]):
        if not isinstance(item, dict):
            continue
        actions = limit_items(
            string_list(item.get("actions", item.get("calls", []))),
            policy.max_actions,
        )
        observations = limit_items(
            string_list(item.get("observations")),
            policy.max_observations,
        )
        projected_observations: list[Any]
        if policy.observation_stats:
            projected_observations = [
                {
                    "chars": len(observation),
                    "text": truncate_text(
                        observation,
                        policy.max_text_chars,
                        report_omitted_chars=policy.report_omitted_chars,
                    ),
                }
                for observation in observations
            ]
        else:
            projected_observations = [
                truncate_text(
                    observation,
                    policy.max_text_chars,
                    report_omitted_chars=policy.report_omitted_chars,
                )
                for observation in observations
            ]
        projected.append({
            "step_index": item.get(
                "step_index",
                item.get(
                    "turn_index",
                    index if policy.use_position_as_step_index_fallback else "",
                ),
            ),
            "input": truncate_text(
                str(item.get("input", item.get("user", "")) or ""),
                policy.max_text_chars,
                report_omitted_chars=policy.report_omitted_chars,
            ),
            "output_file": str(item.get("output_file") or ""),
            "actions": [
                truncate_text(
                    action,
                    policy.max_text_chars,
                    report_omitted_chars=policy.report_omitted_chars,
                )
                for action in actions
            ],
            "observations": projected_observations,
        })
    return projected


def trajectory_to_compact_text(
    trajectory: Trajectory,
    *,
    max_command_chars: int = 1000,
) -> str:
    policy = TrajectoryProjectionPolicy(
        max_agent_text_chars=None,
        max_tool_title_chars=max_command_chars,
        report_omitted_chars=False,
        tool_title_fallback_to_kind=True,
    )
    lines = [f"TASK_ID: {trajectory.task_id}"]
    for step in project_trajectory_steps(trajectory, policy=policy):
        index = int(step["index"]) + 1
        if step["type"] == "tool_call":
            call = step["tool_call"]
            stats = call["content_stats"]
            lines.append(
                f"[{index}] TOOL {call['kind']} {call['title']} status={call['status']} "
                f"output_chars={stats['chars']} output_lines={stats['lines']} output_empty={stats['empty']}"
            )
        else:
            lines.append(f"[{index}] {str(step['type']).upper()}\n{str(step['text']).strip()}")
    return "\n\n".join(lines)


def tool_output_stats(text: str) -> dict[str, Any]:
    return {
        "chars": len(text),
        "lines": 0 if not text else text.count("\n") + 1,
        "empty": not bool(text.strip()),
    }


def truncate_text(text: str, max_chars: int, *, report_omitted_chars: bool = False) -> str:
    if len(text) <= max_chars:
        return text
    if report_omitted_chars:
        omitted = len(text) - max_chars
        return text[:max_chars].rstrip() + f"\n...[truncated {omitted} chars]"
    return text[:max_chars].rstrip() + "\n...[truncated]"


def limit_items(items: list[str], limit: int | None) -> list[str]:
    return items if limit is None else items[:limit]
