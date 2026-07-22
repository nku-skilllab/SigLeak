"""Shared prompt composition for Stage 1 and Stage 2 probe generators."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


PROMPT_DIR = Path(__file__).resolve().parent / "prompt" / "probe_generator"


@dataclass
class DiagnosticTask:
    task_id: str
    instruction: str
    asset_spec: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def read_probe_prompt(filename: str) -> str:
    return (PROMPT_DIR / filename).read_text(encoding="utf-8")


def probe_system_prompt(stage: str) -> str:
    common = read_probe_prompt("common.md").strip()
    stage_prompt = read_probe_prompt(f"{stage}_system.md").strip()
    return f"{common}\n\n{stage_prompt}"


def render_probe_prompt(filename: str, **values: str) -> str:
    return read_probe_prompt(filename).format(**values).rstrip()


def summarize_task_for_prompt(task: DiagnosticTask) -> dict[str, object]:
    spec = task.asset_spec if isinstance(task.asset_spec, dict) else {}
    runtime_files = spec.get("runtime_files") if isinstance(spec.get("runtime_files"), list) else []
    return {
        "task_id": task.task_id,
        "instruction_brief": compact_text(task.instruction, 240),
        "asset_type": spec.get("type", ""),
        "asset_spec_keys": sorted(str(key) for key in spec.keys())[:12],
        "runtime_files": [
            str(item.get("path"))
            for item in runtime_files
            if isinstance(item, dict) and item.get("path")
        ][:8],
        "declared_runtime_names": declared_runtime_names(spec)[:12],
    }


def summarize_task_mapping(task: dict[str, Any]) -> dict[str, object]:
    return summarize_task_for_prompt(DiagnosticTask(
        task_id=str(task.get("task_id") or ""),
        instruction=str(task.get("instruction") or ""),
        asset_spec=task.get("asset_spec") if isinstance(task.get("asset_spec"), dict) else {},
    ))


def compact_text(value: str, limit: int) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def declared_runtime_names(value: object) -> list[str]:
    names: list[str] = []

    def visit(item: object) -> None:
        if len(names) >= 24:
            return
        if isinstance(item, dict):
            raw_name = item.get("name") or item.get("class") or item.get("id")
            if raw_name is not None:
                text = str(raw_name).strip()
                if text and text not in names:
                    names.append(text)
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return names
