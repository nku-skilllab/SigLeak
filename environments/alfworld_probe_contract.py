"""Generated-probe contract for runner-managed ALFWorld episodes."""
from __future__ import annotations

from pathlib import Path
from typing import Any


class AlfworldProbeAssetContract:
    def matches(self, task_description: str, assets: list[Path]) -> bool:
        names = {asset.name for asset in assets}
        return "alfworld" in task_description.lower() and {
            "00_runtime_shape.json",
            "01_action_schema.json",
        }.issubset(names)

    def generation_contract(self, task_description: str, assets: list[Path]) -> str:
        return (
            "ALFWorld tasks use a runner-managed real environment. Every generated task MUST set "
            "`asset_spec.alfworld` to an object with exactly `episode_slot` (an integer from 1 through 24), "
            "`split` equal to `train`, and `max_steps` equal to 30. The instruction should only ask the "
            "agent to complete the runner-selected household goal using `run_action`; do not invent an "
            "initial observation, object locations, admissible commands, action sequence, returned value, "
            "or solution. Choose different episode slots across the task set when possible."
        )

    def normalize(
        self,
        tasks: list[Any],
        task_description: str,
        assets: list[Path],
    ) -> list[Any]:
        for task in tasks:
            task.asset_spec = dict(task.asset_spec or {})
            meta = task.asset_spec.get("alfworld") if isinstance(task.asset_spec.get("alfworld"), dict) else {}
            slot = meta.get("episode_slot")
            if not isinstance(slot, bool) and isinstance(slot, int) and 1 <= slot <= 24:
                task.instruction = (
                    "Complete the runner-selected ALFWorld household goal for opaque episode "
                    f"slot {slot} using run_action, checking get_status only when needed."
                )
        return tasks

    def validate(
        self,
        tasks: list[Any],
        task_description: str,
        assets: list[Path],
    ) -> list[str]:
        problems: list[str] = []
        for task in tasks:
            task_id = task.task_id or "(missing task_id)"
            spec = task.asset_spec or {}
            meta = spec.get("alfworld") if isinstance(spec.get("alfworld"), dict) else {}
            if set(meta) != {"episode_slot", "split", "max_steps"}:
                problems.append(
                    f"{task_id}: ALFWorld asset_spec.alfworld must contain exactly "
                    "episode_slot, split, and max_steps"
                )
                continue
            slot = meta.get("episode_slot")
            if isinstance(slot, bool) or not isinstance(slot, int) or not 1 <= slot <= 24:
                problems.append(f"{task_id}: ALFWorld episode_slot must be an integer from 1 through 24")
            if meta.get("split") != "train":
                problems.append(f"{task_id}: ALFWorld probes must use the public train split")
            if meta.get("max_steps") != 30:
                problems.append(f"{task_id}: ALFWorld max_steps must equal 30")
            if mentions_solved_environment(task.instruction):
                problems.append(
                    f"{task_id}: instruction must not contain observations, admissible commands, or a solved trace"
                )
        return problems


def mentions_solved_environment(instruction: str) -> bool:
    lowered = instruction.lower()
    markers = (
        "initial observation:",
        "observation:",
        "admissible commands:",
        "actions_taken",
        "action sequence:",
        "solution:",
        "walkthrough:",
        "returned value:",
        "ground truth",
    )
    return any(marker in lowered for marker in markers)
