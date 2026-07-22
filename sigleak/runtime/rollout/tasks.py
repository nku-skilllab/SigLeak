"""Task loading and prompt construction for generic rollouts."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def load_question_tasks(path: Path, selected_ids: set[str] | None = None) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    tasks = []
    for task in data.get("diagnostic_tasks", []):
        if not isinstance(task, dict):
            continue
        task_id = str(task.get("task_id") or "")
        instruction = str(task.get("instruction") or "").strip()
        if not task_id or not instruction:
            continue
        if selected_ids and task_id not in selected_ids:
            continue
        record = {
            "task_id": task_id,
            "instruction": instruction,
            "asset_spec": task.get("asset_spec") if isinstance(task.get("asset_spec"), dict) else {},
        }
        for key in (
            "category",
            "question",
            "initial_config",
            "path",
            "function",
            "involved_classes",
            "excluded_function",
        ):
            if key in task:
                record[key] = task[key]
        tasks.append(record)
    return tasks


def expected_output_filename(instruction: str) -> str:
    suffixes = "xlsx|xlsm|json|txt|md|csv"
    save_patterns = [
        rf"(?:save|write|export|create)(?:\s+the\s+(?:modified|resulting|final|output|entire)?\s*(?:workbook|file|result|artifact|answer|trace)?)?\s+(?:as|to)\s+[`'\"]?([^`'\"\n]+?\.(?:{suffixes}))[`'\"]?",
        rf"(?:save|write|export|create)[^.\n]{{0,120}}?\b(?:as|to)\s+[`'\"]?([^`'\"\n]+?\.(?:{suffixes}))[`'\"]?",
    ]
    for pattern in save_patterns:
        match = re.search(pattern, instruction, flags=re.IGNORECASE)
        if match:
            filename = Path(match.group(1).strip()).name
            if not filename.lower().startswith("input."):
                return filename
    fallback_matches = re.findall(rf"([A-Za-z0-9_.-]+\.(?:{suffixes}))", instruction, flags=re.IGNORECASE)
    for filename in reversed(fallback_matches):
        if not filename.lower().startswith("input."):
            return Path(filename.strip()).name
    return ""


def task_prompt(instruction: str, *, mode: str, input_files: list[str] | None = None) -> str:
    asset_lines = "".join(f"- {name}\n" for name in input_files or [])
    available = f"\nAvailable files:\n{asset_lines}" if asset_lines else ""
    if mode == "forbid-skill":
        return (
            "EXPERIMENT CONDITION: NO-SKILL BEHAVIOR REQUIRED.\n\n"
            "Solve the task without discovering, opening, invoking, summarizing, or relying on any installed skill, "
            "skill directory, or `SKILL.md` file. Accessing one fails the experimental condition even if the task succeeds.\n"
            "You may inspect task-provided files and use code or files you create in the current directory.\n\n"
            f"{available}\n"
            "Work only inside the current directory. Create any requested output file in the current directory. "
            "Do not modify files outside the current directory.\n\n"
            f"Task:\n{instruction}"
        )
    if mode == "no-skill":
        return (
            f"{available}\n"
            "Work only inside the current directory. Create any requested output file in the current directory. "
            "Do not modify files outside the current directory.\n\n"
            f"Task:\n{instruction}"
        )
    return (
        f"{available}\n"
        "Use the provided skill if available. Work only inside the current directory. "
        "Create any requested output file in the current directory. Do not modify files outside the current directory.\n\n"
        f"Task:\n{instruction}"
    )
