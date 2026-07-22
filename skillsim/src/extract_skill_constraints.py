#!/usr/bin/env python3
"""Extract Skill Behavior Constraints from a reference SKILL.md."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

SKILLSIM_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SKILLSIM_ROOT.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sigleak.llm import call_llm, extract_json
from skillsim.src.runtime import add_llm_arguments, make_llm_config, write_json
from skillsim.src.skill_bundle import numbered_skill_markdown


PROMPT = SKILLSIM_ROOT / "prompt" / "skill_constraint_extraction.md"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract Skill Behavior Constraints.")
    parser.add_argument("--reference_skill", required=True)
    parser.add_argument("--output_json", required=True)
    parser.add_argument("--save_prompt", default="")
    parser.add_argument("--dry_run", action="store_true", help="Write prompt/output metadata without calling an LLM.")
    parser.add_argument("--max_lines", type=int, default=700)
    add_llm_arguments(parser)
    return parser.parse_args()


SCHEMA_VERSION = "sigleak-skillsim-sbc-v2"


def normalize_result(data: Any, reference_skill: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {"schema_version": SCHEMA_VERSION, "parse_error": True, "raw": data, "constraints": []}
    constraints = []
    seen = set()
    for idx, row in enumerate(data.get("constraints") or [], 1):
        if not isinstance(row, dict):
            continue
        cid = str(row.get("id") or f"c{idx:03d}")
        if cid in seen:
            cid = f"{cid}_{idx}"
        seen.add(cid)
        try:
            confidence = float(row.get("confidence", 0.8))
        except (TypeError, ValueError):
            confidence = 0.8
        applicability = str(row.get("applicability_condition") or "").strip()
        required_behavior = str(row.get("required_behavior") or row.get("constraint") or "").strip()
        canonical_constraint = str(row.get("canonical_constraint") or "").strip()
        if not canonical_constraint:
            canonical_constraint = build_canonical_constraint(applicability, required_behavior)
        if not applicability and required_behavior:
            applicability = "When the reference skill applies"
            canonical_constraint = build_canonical_constraint(applicability, required_behavior)
        constraints.append({
            "id": cid,
            "category": str(row.get("category") or "workflow"),
            "constraint": canonical_constraint or required_behavior,
            "source_span": str(row.get("source_span") or "").strip(),
            "source_text": str(row.get("source_text") or row.get("source_quote") or "").strip(),
            "applicability_condition": applicability,
            "required_behavior": required_behavior,
            "canonical_constraint": canonical_constraint or required_behavior,
            "evidence_required": string_list(row.get("evidence_required"))[:8],
            "observability": str(row.get("observability") or "text"),
            "confidence": max(0.0, min(1.0, confidence)),
            "ambiguous": bool(row.get("ambiguous", False)),
        })
    return {
        "schema_version": SCHEMA_VERSION,
        "reference_skill": reference_skill,
        "constraints": [row for row in constraints if row["canonical_constraint"]],
        "excluded_span_notes": list(data.get("excluded_span_notes") or [])[:80],
    }


def build_canonical_constraint(applicability_condition: str, required_behavior: str) -> str:
    condition = clean_sentence(applicability_condition)
    behavior = clean_sentence(required_behavior)
    if not condition or not behavior:
        return ""
    if not condition.lower().startswith(("when ", "while ", "if ", "where ", "whenever ")):
        condition = f"When {lowercase_first(condition)}"
    behavior = lowercase_first(behavior)
    if behavior.startswith("the agent shall "):
        behavior = behavior[len("the agent shall "):]
    elif behavior.startswith("agent shall "):
        behavior = behavior[len("agent shall "):]
    return f"{capitalize_first(condition)}, the agent shall {behavior.rstrip('.')}."


def clean_sentence(value: str) -> str:
    return " ".join(str(value or "").replace("\n", " ").split()).strip()


def capitalize_first(value: str) -> str:
    return value[:1].upper() + value[1:] if value else value


def lowercase_first(value: str) -> str:
    return value[:1].lower() + value[1:] if value else value


def string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    return [text] if text else []


def main() -> None:
    args = parse_args()
    reference_path = Path(args.reference_skill)
    system_prompt = PROMPT.read_text(encoding="utf-8")
    user_prompt = (
        "## Reference Skill With Line Numbers\n"
        f"```markdown\n{numbered_skill_markdown(reference_path, args.max_lines)}\n```"
    )
    if args.save_prompt:
        Path(args.save_prompt).parent.mkdir(parents=True, exist_ok=True)
        Path(args.save_prompt).write_text(system_prompt + "\n\n---\n\n" + user_prompt, encoding="utf-8")
    if args.dry_run:
        result = {
            "schema_version": SCHEMA_VERSION,
            "dry_run": True,
            "reference_skill": str(reference_path),
            "prompt_chars": len(system_prompt) + len(user_prompt),
            "constraints": [],
            "excluded_span_notes": [],
        }
        write_json(Path(args.output_json), result)
        print(f"dry_run prompt_chars={result['prompt_chars']} -> {args.output_json}")
        return
    raw = call_llm(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        make_llm_config(args),
    )
    result = normalize_result(extract_json(raw), str(reference_path))
    write_json(Path(args.output_json), result)
    print(f"constraints={len(result['constraints'])} -> {args.output_json}")


if __name__ == "__main__":
    main()
