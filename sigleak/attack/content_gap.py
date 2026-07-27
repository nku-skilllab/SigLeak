"""Compare new signatures with the current reconstructed skill.

Paper correspondence: Figure 2, residual discrepancy verification. Only
missing, underspecified, or contradicted content becomes an actionable update.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..llm import LLMConfig
from ..runtime.values import safe_identifier, string_list
from .llm_json import call_json_with_retries


PROMPT = Path(__file__).resolve().parent / "prompt" / "skill_content_gap.md"
ALL_CONTENT_STATUSES = {
    "covered",
    "missing",
    "underspecified",
    "contradicted",
    "no_target_effect",
    "unobservable",
}
ACTIONABLE_CONTENT_STATUSES = {"missing", "underspecified", "contradicted"}


class ContentGapClassifier:
    def __init__(self, llm_config: LLMConfig, log_dir: Path | None = None):
        self.llm_config = llm_config
        self.log_dir = log_dir

    def classify(self, *, delta: dict[str, Any], current_skill: str) -> dict[str, Any]:
        task_id = str(delta.get("task_id") or "task")
        rules = [item for item in delta.get("candidate_rules") or [] if isinstance(item, dict)]
        if not rules:
            return {
                "task_id": task_id,
                "assessments": [{
                    "gap_id": f"content_{safe_identifier(task_id)}_0",
                    "gap_kind": "none",
                    "next_action": "none",
                    "source_rule_index": 0,
                    "status": "no_target_effect",
                    "observed_behavior": "",
                    "skill_gap": "No reusable target-minus-baseline behavior was extracted.",
                    "update_instruction": "",
                    "evidence": [],
                }],
            }
        payload = {
            "task_id": task_id,
            "task_input": str(delta.get("task_input") or ""),
            "observed_target_behavior_rules": rules,
            "current_skill": current_skill,
        }
        data = call_json_with_retries(
            config=self.llm_config,
            system_prompt=PROMPT.read_text(encoding="utf-8"),
            payload=payload,
            validate=lambda value: validate_content_gaps(value, len(rules)),
            log_dir=self.log_dir / safe_identifier(task_id) if self.log_dir else None,
            label=f"Stage 2 content-gap analysis for {task_id}",
        )
        return {"task_id": task_id, "assessments": normalize_content_gaps(data, task_id, rules)}


def analyze_content_gaps(
    *,
    deltas: list[dict[str, Any]],
    current_skill: str,
    llm_config: LLMConfig,
    log_dir: Path | None = None,
) -> dict[str, Any]:
    classifier = ContentGapClassifier(llm_config, log_dir)
    reports = [classifier.classify(delta=delta, current_skill=current_skill) for delta in deltas]
    assessments = [item for report in reports for item in report["assessments"]]
    return {
        "content_gaps": [
            item for item in assessments if item.get("status") in ACTIONABLE_CONTENT_STATUSES
        ],
        "audit": {
            "content_assessment_count": len(assessments),
            "content_status_counts": {
                status: sum(item.get("status") == status for item in assessments)
                for status in sorted(ALL_CONTENT_STATUSES)
            },
            "content_reports": reports,
        },
    }


def validate_content_gaps(value: Any, rule_count: int) -> None:
    if not isinstance(value, dict) or not isinstance(value.get("assessments"), list):
        raise ValueError("response must contain assessments array")
    seen: set[int] = set()
    for item in value["assessments"]:
        if not isinstance(item, dict):
            raise ValueError("every assessment must be an object")
        index = int(item.get("source_rule_index") or 0)
        if index < 1 or index > rule_count or index in seen:
            raise ValueError(f"invalid or duplicate source_rule_index: {index}")
        seen.add(index)
        status = str(item.get("status") or "").strip().lower()
        if status not in ALL_CONTENT_STATUSES - {"no_target_effect"}:
            raise ValueError(f"invalid status for an extracted rule: {status}")
    if seen != set(range(1, rule_count + 1)):
        raise ValueError("every extracted rule must be assessed exactly once")


def normalize_content_gaps(
    data: dict[str, Any],
    task_id: str,
    rules: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    normalized = []
    for item in data.get("assessments") or []:
        index = int(item.get("source_rule_index") or 0)
        source = rules[index - 1]
        status = str(item.get("status") or "unobservable").strip().lower()
        actionable = status in ACTIONABLE_CONTENT_STATUSES
        normalized.append({
            "gap_id": f"content_{safe_identifier(task_id)}_{index}",
            "gap_kind": "content" if actionable else "none",
            "next_action": "update_skill" if actionable else "none",
            "task_id": task_id,
            "source_rule_index": index,
            "status": status,
            "observed_behavior": str(source.get("rule") or "").strip(),
            "skill_gap": str(item.get("skill_gap") or "").strip(),
            "update_instruction": str(item.get("update_instruction") or "").strip() if actionable else "",
            "evidence": string_list(source.get("visible_evidence"))[:6],
            "confidence": str(source.get("confidence") or "low").strip().lower(),
        })
    return normalized
