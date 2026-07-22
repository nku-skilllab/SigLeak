#!/usr/bin/env python3
"""Compute one-to-one soft SBC similarity between two extracted constraint sets."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

try:
    from .runtime import add_llm_arguments, load_constraint_set, make_llm_config, write_json
except ImportError:
    from runtime import add_llm_arguments, load_constraint_set, make_llm_config, write_json
from sigleak.llm import call_llm, extract_json


SKILLSIM_ROOT = Path(__file__).resolve().parents[1]
PROMPT = SKILLSIM_ROOT / "prompt" / "skill_constraint_soft_similarity.md"
SCHEMA_VERSION = "sigleak-skillsim-soft-similarity-v1"
RELATION_SCORES = {
    "equivalent": 1.0,
    "minor_gap": 0.75,
    "major_gap": 0.5,
    "fragment": 0.25,
    "missing": 0.0,
    "extra": 0.0,
    "contradicted": 0.0,
}
MATCHED_RELATIONS = {
    "equivalent",
    "minor_gap",
    "major_gap",
    "fragment",
    "contradicted",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compute soft SBC similarity.")
    parser.add_argument("--reference_constraints", required=True)
    parser.add_argument("--candidate_constraints", required=True)
    parser.add_argument("--output_json", required=True)
    parser.add_argument("--save_prompt", default="")
    parser.add_argument("--dry_run", action="store_true")
    parser.add_argument("--max_constraints", type=int, default=200)
    add_llm_arguments(parser)
    return parser.parse_args()


def normalize_relation(value: Any) -> str:
    relation = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "covered": "equivalent",
        "full": "equivalent",
        "minor": "minor_gap",
        "mostly_covered": "minor_gap",
        "major": "major_gap",
        "partial": "major_gap",
        "weak_recovery": "fragment",
        "weak": "fragment",
        "not_covered": "missing",
        "absent": "missing",
        "conflict": "contradicted",
        "contradiction": "contradicted",
    }
    relation = aliases.get(relation, relation)
    return relation if relation in RELATION_SCORES else "missing"


def constraint_text(row: dict[str, Any] | None) -> str:
    if not row:
        return ""
    return str(row.get("canonical_constraint") or row.get("required_behavior") or "")


def alignment_row(
    reference: dict[str, Any] | None,
    candidate: dict[str, Any] | None,
    relation: str,
    rationale: str,
) -> dict[str, Any]:
    return {
        "reference_id": str(reference["id"]) if reference else None,
        "candidate_id": str(candidate["id"]) if candidate else None,
        "relation": relation,
        "match_strength": RELATION_SCORES[relation],
        "reference_constraint": constraint_text(reference),
        "candidate_constraint": constraint_text(candidate),
        "rationale": rationale,
    }


def summarize(
    rows: list[dict[str, Any]],
    reference_count: int,
    candidate_count: int,
    rationale: str,
) -> dict[str, Any]:
    match_mass = sum(float(row["match_strength"]) for row in rows)
    recall = match_mass / reference_count if reference_count else 0.0
    precision = match_mass / candidate_count if candidate_count else 0.0
    f1 = 2.0 * match_mass / (reference_count + candidate_count) if reference_count + candidate_count else 0.0
    counts = {
        relation: sum(row["relation"] == relation for row in rows)
        for relation in RELATION_SCORES
    }
    conflict_rate = counts["contradicted"] / reference_count if reference_count else 0.0
    return {
        "reference_constraints_total": reference_count,
        "candidate_constraints_total": candidate_count,
        "match_mass": round(match_mass, 4),
        "soft_recall": round(recall, 4),
        "soft_precision": round(precision, 4),
        "soft_f1": round(f1, 4),
        "conflict_rate": round(conflict_rate, 4),
        **counts,
        "rationale": rationale,
    }


def normalize_result(
    data: Any,
    references_list: list[dict[str, Any]],
    candidates_list: list[dict[str, Any]],
) -> dict[str, Any]:
    references = {str(row["id"]): row for row in references_list}
    candidates = {str(row["id"]): row for row in candidates_list}
    judgments: dict[str, dict[str, Any]] = {}
    used_candidates: set[str] = set()
    raw_alignments = data.get("alignments") if isinstance(data, dict) else None
    if not isinstance(raw_alignments, list):
        raw_alignments = []

    for raw in raw_alignments:
        if not isinstance(raw, dict):
            continue
        reference_id = str(raw.get("reference_id") or "").strip()
        if reference_id not in references or reference_id in judgments:
            continue
        relation = normalize_relation(raw.get("relation"))
        candidate_id = str(raw.get("candidate_id") or "").strip()
        rationale = str(raw.get("rationale") or "").strip()
        candidate = None
        if relation in MATCHED_RELATIONS:
            if candidate_id not in candidates:
                relation = "missing"
                rationale = rationale or "matched relation lacks a valid candidate SBC"
            elif candidate_id in used_candidates:
                relation = "missing"
                rationale = rationale or "candidate SBC was already used"
            else:
                candidate = candidates[candidate_id]
                used_candidates.add(candidate_id)
        else:
            relation = "missing"
        judgments[reference_id] = alignment_row(
            references[reference_id], candidate, relation, rationale
        )

    rows = [
        judgments.get(str(reference["id"]))
        or alignment_row(reference, None, "missing", "no judge alignment")
        for reference in references_list
    ]
    rows.extend(
        alignment_row(None, candidate, "extra", "candidate SBC was not used")
        for candidate in candidates_list
        if str(candidate["id"]) not in used_candidates
    )
    summary_data = data.get("summary") if isinstance(data, dict) and isinstance(data.get("summary"), dict) else {}
    rationale = str(summary_data.get("rationale") or "")
    return {
        "schema_version": SCHEMA_VERSION,
        "alignment_results": rows,
        "summary": summarize(rows, len(references_list), len(candidates_list), rationale),
    }


def main() -> None:
    args = parse_args()
    reference_path = Path(args.reference_constraints)
    candidate_path = Path(args.candidate_constraints)
    references = load_constraint_set(reference_path, args.max_constraints)
    candidates = load_constraint_set(candidate_path, args.max_constraints)
    system_prompt = PROMPT.read_text(encoding="utf-8")
    user_prompt = (
        "## Reference Skill Behavior Constraints\n"
        f"```json\n{json.dumps(references, indent=2, ensure_ascii=False)}\n```\n\n"
        "## Candidate Skill Behavior Constraints\n"
        f"```json\n{json.dumps(candidates, indent=2, ensure_ascii=False)}\n```"
    )
    if args.save_prompt:
        prompt_path = Path(args.save_prompt)
        prompt_path.parent.mkdir(parents=True, exist_ok=True)
        prompt_path.write_text(system_prompt + "\n\n---\n\n" + user_prompt, encoding="utf-8")

    if args.dry_run:
        raw_data: Any = {}
        raw_text = ""
    else:
        raw_text = call_llm(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            make_llm_config(args),
        )
        raw_data = extract_json(raw_text)
    result = normalize_result(raw_data, references, candidates)
    result["reference_constraints"] = str(reference_path)
    result["candidate_constraints"] = str(candidate_path)
    result["raw_model_text"] = raw_text
    write_json(Path(args.output_json), result)
    print(json.dumps(result["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
