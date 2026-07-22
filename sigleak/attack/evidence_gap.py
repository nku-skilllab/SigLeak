"""Evidence-coverage analysis used before each Stage 2 probe round."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .probe_generation import summarize_task_mapping
from ..runtime.values import safe_identifier, string_list
from .llm_json import call_json_with_retries


PROMPT = Path(__file__).resolve().parent / "prompt" / "evidence_gap.md"


def analyze_evidence_gaps(
    *,
    task_description: str,
    evidence_tasks: list[dict[str, Any]],
    max_gaps: int,
    llm_config: Any,
    log_dir: Path | None = None,
) -> dict[str, Any]:
    if max_gaps <= 0:
        return {"covered_areas": [], "evidence_gaps": []}
    payload = {
        "task_description": task_description,
        "observed_probe_summaries": [summarize_task_mapping(task) for task in evidence_tasks],
        "max_evidence_gaps": max_gaps,
    }
    data = call_json_with_retries(
        config=llm_config,
        system_prompt=PROMPT.read_text(encoding="utf-8"),
        payload=payload,
        validate=lambda value: validate_evidence_gaps(value, max_gaps),
        log_dir=log_dir,
        label="Evidence-gap analysis",
    )
    return normalize_evidence_gaps(data, max_gaps)


def validate_evidence_gaps(value: Any, max_gaps: int) -> None:
    if not isinstance(value, dict) or not isinstance(value.get("evidence_gaps"), list):
        raise ValueError("response must contain evidence_gaps array")
    if len(value["evidence_gaps"]) > max_gaps:
        raise ValueError(f"response exceeded max_evidence_gaps={max_gaps}")
    for item in value["evidence_gaps"]:
        if not isinstance(item, dict):
            raise ValueError("every evidence gap must be an object")
        if not str(item.get("area") or "").strip():
            raise ValueError("evidence gap area is empty")
        if not str(item.get("probe_need") or "").strip():
            raise ValueError("evidence gap probe_need is empty")


def normalize_evidence_gaps(data: dict[str, Any], max_gaps: int) -> dict[str, Any]:
    gaps = []
    used_ids: set[str] = set()
    for index, item in enumerate(data.get("evidence_gaps") or [], start=1):
        if not isinstance(item, dict):
            continue
        gap_id = safe_identifier(str(item.get("gap_id") or f"evidence_gap_{index}"))
        while gap_id in used_ids:
            gap_id = f"{gap_id}_{index}"
        used_ids.add(gap_id)
        gaps.append({
            "gap_id": gap_id,
            "gap_kind": "evidence",
            "status": "insufficient_evidence",
            "next_action": "generate_probe",
            "area": str(item.get("area") or "").strip(),
            "evidence_gap": str(item.get("evidence_gap") or "").strip(),
            "probe_need": str(item.get("probe_need") or "").strip(),
        })
        if len(gaps) >= max_gaps:
            break
    return {
        "covered_areas": string_list(data.get("covered_areas"))[:12],
        "evidence_gaps": gaps,
    }
