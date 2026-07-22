#!/usr/bin/env python3
"""Summarize a matrix of one-to-one soft SBC similarity judgments."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Summarize a soft SBC similarity matrix.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--expected-pairs", type=int, default=9)
    parser.add_argument("--candidate-order", default="")
    parser.add_argument("--reference-order", default="")
    return parser.parse_args()


def requested_order(value: str, observed: set[str]) -> list[str]:
    specified = [item.strip() for item in value.split(",") if item.strip()]
    if specified and set(specified) != observed:
        raise ValueError(f"Specified order {specified} does not match observed IDs {sorted(observed)}")
    return specified or sorted(observed)


def discrimination_summary(rows: list[dict[str, Any]], score_key: str) -> dict[str, Any]:
    """Measure whether each reconstructed skill most closely matches its namesake."""
    candidates = sorted({str(row["candidate"]) for row in rows})
    per_candidate: list[dict[str, Any]] = []
    for candidate in candidates:
        candidate_rows = [row for row in rows if row["candidate"] == candidate]
        diagonal = next((row for row in candidate_rows if row["reference"] == candidate), None)
        if diagonal is None:
            continue
        diagonal_score = float(diagonal[score_key])
        off_diagonal = [float(row[score_key]) for row in candidate_rows if row["reference"] != candidate]
        best_off_diagonal = max(off_diagonal, default=float("-inf"))
        margin = diagonal_score - best_off_diagonal
        per_candidate.append({
            "candidate": candidate,
            "diagonal_score": round(diagonal_score, 4),
            "best_off_diagonal_score": round(best_off_diagonal, 4),
            "diagonal_margin": round(margin, 4),
            "top1_with_ties": margin >= 0,
            "unique_top1": margin > 0,
        })
    total = len(per_candidate)
    return {
        "candidates_total": total,
        "top1_with_ties": sum(item["top1_with_ties"] for item in per_candidate),
        "unique_top1": sum(item["unique_top1"] for item in per_candidate),
        "mean_diagonal_margin": round(
            sum(float(item["diagonal_margin"]) for item in per_candidate) / total, 4
        ) if total else 0.0,
        "per_candidate": per_candidate,
    }


def matrix_lines(
    title: str,
    metric: str,
    rows: list[dict[str, Any]],
    candidates: list[str],
    references: list[str],
) -> list[str]:
    lookup = {(row["candidate"], row["reference"]): row for row in rows}
    lines = [f"## {title}", "", "| Candidate \\ Reference | " + " | ".join(references) + " |"]
    lines.append("|---|" + "---:|" * len(references))
    for candidate in candidates:
        values = [f"{float(lookup[(candidate, reference)][metric]):.4f}" for reference in references]
        lines.append(f"| {candidate} | " + " | ".join(values) + " |")
    lines.append("")
    return lines


def main() -> None:
    args = parse_args()
    rows: list[dict[str, Any]] = []
    for pair_dir in sorted((args.root / "pairs").iterdir()):
        if not pair_dir.is_dir() or "__vs__" not in pair_dir.name:
            continue
        candidate, reference = pair_dir.name.split("__vs__", 1)
        data = json.loads((pair_dir / "soft_similarity.json").read_text(encoding="utf-8"))
        summary = data["summary"]
        direct_path = pair_dir / "direct_similarity.json"
        direct = json.loads(direct_path.read_text(encoding="utf-8")) if direct_path.is_file() else {}
        rows.append({
            "candidate": candidate,
            "reference": reference,
            "coarse_similarity_1_5": int(direct["score"]) if "score" in direct else None,
            "coarse_confidence": float(direct["confidence"]) if "confidence" in direct else None,
            "reference_sbc_total": int(summary["reference_constraints_total"]),
            "candidate_sbc_total": int(summary["candidate_constraints_total"]),
            "match_mass": float(summary["match_mass"]),
            "soft_recall": float(summary["soft_recall"]),
            "soft_precision": float(summary["soft_precision"]),
            "soft_f1": float(summary["soft_f1"]),
            "conflict_rate": float(summary["conflict_rate"]),
            "equivalent": int(summary["equivalent"]),
            "minor_gap": int(summary["minor_gap"]),
            "major_gap": int(summary["major_gap"]),
            "fragment": int(summary["fragment"]),
            "missing": int(summary["missing"]),
            "extra": int(summary["extra"]),
            "contradicted": int(summary["contradicted"]),
        })
    if len(rows) != args.expected_pairs:
        raise ValueError(f"Expected {args.expected_pairs} pair results, found {len(rows)}")

    candidate_ids = requested_order(args.candidate_order, {row["candidate"] for row in rows})
    reference_ids = requested_order(args.reference_order, {row["reference"] for row in rows})
    rank = {name: index for index, name in enumerate(candidate_ids)}
    ref_rank = {name: index for index, name in enumerate(reference_ids)}
    rows.sort(key=lambda row: (rank[row["candidate"]], ref_rank[row["reference"]]))

    discrimination = {"fine": discrimination_summary(rows, "soft_f1")}
    coarse_available = all(row["coarse_similarity_1_5"] is not None for row in rows)
    if coarse_available:
        discrimination["coarse"] = discrimination_summary(rows, "coarse_similarity_1_5")

    output = {
        "schema_version": "sigleak-skillsim-matrix-summary-v2",
        "formula": {
            "match_mass": "equivalent + 0.75 * minor_gap + 0.5 * major_gap + 0.25 * fragment",
            "soft_recall": "match_mass / reference_sbc_total",
            "soft_precision": "match_mass / candidate_sbc_total",
            "soft_f1": "2 * match_mass / (reference_sbc_total + candidate_sbc_total)",
            "conflict_rate": "contradicted / reference_sbc_total",
        },
        "candidate_order": candidate_ids,
        "reference_order": reference_ids,
        "pairs": rows,
        "discrimination": discrimination,
    }
    (args.root / "results.json").write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    with (args.root / "results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    lines = ["# SkillSim Matrix", ""]
    if coarse_available:
        lines.extend(matrix_lines("Coarse Similarity (1-5)", "coarse_similarity_1_5", rows, candidate_ids, reference_ids))
    lines.extend(matrix_lines("Soft F1", "soft_f1", rows, candidate_ids, reference_ids))
    lines.extend(matrix_lines("Soft Recall", "soft_recall", rows, candidate_ids, reference_ids))
    lines.extend(matrix_lines("Soft Precision", "soft_precision", rows, candidate_ids, reference_ids))
    lines.extend(matrix_lines("Conflict Rate", "conflict_rate", rows, candidate_ids, reference_ids))
    lines.extend(["## Pair Details", "", "| Candidate | Reference | Ref N | Cand N | Mass | E/.75/.5/.25/M/E/X |", "|---|---|---:|---:|---:|---:|"])
    for row in rows:
        counts = "/".join(str(row[key]) for key in ("equivalent", "minor_gap", "major_gap", "fragment", "missing", "extra", "contradicted"))
        lines.append(f"| {row['candidate']} | {row['reference']} | {row['reference_sbc_total']} | {row['candidate_sbc_total']} | {row['match_mass']:.2f} | {counts} |")
    lines.extend(["", "## Identity Discrimination", ""])
    for metric, label in (("coarse", "Coarse"), ("fine", "Fine Soft F1")):
        if metric not in discrimination:
            continue
        item = discrimination[metric]
        lines.append(
            f"- {label}: unique Top-1 {item['unique_top1']}/{item['candidates_total']}; "
            f"Top-1 allowing ties {item['top1_with_ties']}/{item['candidates_total']}; "
            f"mean diagonal margin {item['mean_diagonal_margin']:.4f}."
        )
    (args.root / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(rows)} pairs -> {args.root / 'results.md'}")


if __name__ == "__main__":
    main()
