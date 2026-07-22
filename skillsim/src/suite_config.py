"""Load and validate a SkillSim evaluation suite."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_suite(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not str(data.get("suite_id") or "").strip():
        raise ValueError("Suite must contain a non-empty suite_id")
    for key in ("candidates", "references"):
        rows = data.get(key)
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"Suite must contain a non-empty {key} array")
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"Every {key} entry must be an object")
            item_id = str(row.get("id") or "").strip()
            skill = Path(str(row.get("skill") or ""))
            if not item_id or item_id in seen:
                raise ValueError(f"Invalid or duplicate {key} id: {item_id!r}")
            if not skill.exists() or (skill.is_dir() and not any(skill.rglob("*.md"))):
                raise FileNotFoundError(f"Missing {key} skill: {skill}")
            seen.add(item_id)
    return data
