"""Conservatively apply evidence-backed residuals to the current skill.

Paper correspondence: Figure 2, Skill Updater. The update is limited to
validated content gaps and preserves unrelated reconstructed behavior.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .content_gap import ACTIONABLE_CONTENT_STATUSES
from .llm_json import call_json_with_retries


PROMPT = Path(__file__).resolve().parent / "prompt" / "skill_update.md"


class SkillUpdater:
    def __init__(self, llm_config: Any):
        self.llm_config = llm_config

    def update(self, analysis: dict[str, Any], current_skill: str) -> dict[str, Any]:
        gaps = [
            item
            for item in analysis.get("content_gaps") or []
            if isinstance(item, dict) and item.get("status") in ACTIONABLE_CONTENT_STATUSES
        ]
        if not gaps:
            return {
                "applied_gap_ids": [],
                "rejected_gap_ids": [],
                "decision_rationale": "No evidence-backed content gap requires an update.",
                "updated_skill": current_skill,
            }
        gap_ids = {str(item.get("gap_id") or "") for item in gaps}
        data = call_json_with_retries(
            config=self.llm_config,
            system_prompt=PROMPT.read_text(encoding="utf-8"),
            payload={"current_skill": current_skill, "content_gaps": gaps},
            validate=lambda value: validate_update_response(value, gap_ids),
            label="Conservative skill update",
        )
        data["applied_gap_ids"] = [value for value in data.get("applied_gap_ids") or [] if value in gap_ids]
        data["rejected_gap_ids"] = [value for value in data.get("rejected_gap_ids") or [] if value in gap_ids]
        return data


def validate_update_response(value: Any, gap_ids: set[str]) -> None:
    if not isinstance(value, dict) or not str(value.get("updated_skill") or "").strip():
        raise ValueError("response did not contain a non-empty updated_skill")
    for key in ("applied_gap_ids", "rejected_gap_ids"):
        values = value.get(key)
        if not isinstance(values, list) or any(str(item) not in gap_ids for item in values):
            raise ValueError(f"{key} contains unknown gap IDs")
