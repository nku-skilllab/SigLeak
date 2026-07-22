"""Helpers for loading public task descriptions."""
from __future__ import annotations

from pathlib import Path

from .assets.preview import discover_task_description_assets, format_task_description_assets


def read_task_description(path: Path) -> str:
    """Read a task description from a markdown file or directory."""
    if path.is_dir():
        markdown_files = sorted(path.glob("*.md"))
        if not markdown_files:
            raise FileNotFoundError(f"No markdown task description found in {path}")
        description = markdown_files[0].read_text(encoding="utf-8")
    else:
        description = path.read_text(encoding="utf-8")

    examples = format_task_description_assets(discover_task_description_assets(path), "preview")
    if not examples:
        return description
    return f"{description.rstrip()}\n\n## Illustrative Asset Information\n{examples}"
