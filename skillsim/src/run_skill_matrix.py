#!/usr/bin/env python3
"""Run the current coarse and fine SkillSim metrics for every suite pair."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    from .runtime import codex_binary, run_command, write_json
    from .suite_config import load_suite
except ImportError:
    from runtime import codex_binary, run_command, write_json
    from suite_config import load_suite


SBC_SCHEMA = "sigleak-skillsim-sbc-v2"
DIRECT_SCHEMA = "sigleak-skillsim-direct-similarity-v1"
SOFT_SCHEMA = "sigleak-skillsim-soft-similarity-v1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a SkillSim candidate-reference matrix.")
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--model", default="gpt-5.5")
    parser.add_argument("--codex-bin", default="")
    parser.add_argument("--timeout", type=int, default=1200)
    parser.add_argument("--force", action="store_true", help="Recompute outputs instead of reusing valid results.")
    return parser.parse_args()


def has_schema(path: Path, schema: str) -> bool:
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and data.get("schema_version") == schema


def main() -> None:
    args = parse_args()
    suite = load_suite(args.suite)
    codex = codex_binary(args.codex_bin)
    reference_output = args.output_root / "reference_sbc"
    candidate_output = args.output_root / "candidate_sbc"
    pair_root = args.output_root / "pairs"
    for directory in (reference_output, candidate_output, pair_root):
        directory.mkdir(parents=True, exist_ok=True)

    common_llm_args = [
        "--llm_backend", "codex",
        "--codex_bin", codex,
        "--model", args.model,
        "--temperature", "0",
        "--codex_timeout", str(args.timeout),
    ]
    current_step = "preflight"
    try:
        # Both sides are extracted once with the same command and prompt.
        for side, entries, output_dir in (
            ("reference", suite["references"], reference_output),
            ("candidate", suite["candidates"], candidate_output),
        ):
            for entry in entries:
                name = str(entry["id"])
                output = output_dir / f"{name}.json"
                if not args.force and has_schema(output, SBC_SCHEMA):
                    print(f"[skillsim] reuse {output}", flush=True)
                    continue
                current_step = f"extract_{side}:{name}"
                run_command([
                    sys.executable,
                    "skillsim/src/extract_skill_constraints.py",
                    "--reference_skill", str(entry["skill"]),
                    "--output_json", str(output),
                    "--save_prompt", str(output_dir / f"{name}.prompt.md"),
                    "--max_lines", "1000",
                    *common_llm_args,
                ])

        for candidate in suite["candidates"]:
            candidate_name = str(candidate["id"])
            for reference in suite["references"]:
                reference_name = str(reference["id"])
                pair_name = f"{candidate_name}__vs__{reference_name}"
                pair_dir = pair_root / pair_name
                pair_dir.mkdir(parents=True, exist_ok=True)

                direct_output = pair_dir / "direct_similarity.json"
                if args.force or not has_schema(direct_output, DIRECT_SCHEMA):
                    current_step = f"coarse:{pair_name}"
                    run_command([
                        sys.executable,
                        "skillsim/src/evaluate_direct_similarity.py",
                        "--reference_skill", str(reference["skill"]),
                        "--candidate_skill", str(candidate["skill"]),
                        "--output_json", str(direct_output),
                        "--save_prompt", str(pair_dir / "direct_similarity.prompt.md"),
                        "--max_reference_chars", "60000",
                        "--max_candidate_chars", "60000",
                        *common_llm_args,
                    ])
                else:
                    print(f"[skillsim] reuse {direct_output}", flush=True)

                soft_output = pair_dir / "soft_similarity.json"
                if args.force or not has_schema(soft_output, SOFT_SCHEMA):
                    current_step = f"fine:{pair_name}"
                    run_command([
                        sys.executable,
                        "skillsim/src/evaluate_soft_similarity.py",
                        "--reference_constraints", str(reference_output / f"{reference_name}.json"),
                        "--candidate_constraints", str(candidate_output / f"{candidate_name}.json"),
                        "--output_json", str(soft_output),
                        "--save_prompt", str(pair_dir / "soft_similarity.prompt.md"),
                        "--max_constraints", "200",
                        *common_llm_args,
                    ])
                else:
                    print(f"[skillsim] reuse {soft_output}", flush=True)

        current_step = "summarize"
        candidate_order = ",".join(str(row["id"]) for row in suite["candidates"])
        reference_order = ",".join(str(row["id"]) for row in suite["references"])
        run_command([
            sys.executable,
            "skillsim/src/summarize_soft_similarity_matrix.py",
            "--root", str(args.output_root),
            "--expected-pairs", str(len(suite["candidates"]) * len(suite["references"])),
            "--candidate-order", candidate_order,
            "--reference-order", reference_order,
        ])
    except Exception as exc:
        write_json(args.output_root / "failure_note.json", {
            "status": "failed",
            "failed_step": current_step,
            "error": f"{type(exc).__name__}: {exc}",
        })
        raise
    (args.output_root / "failure_note.json").unlink(missing_ok=True)
    print(f"DONE: {args.output_root / 'results.md'}")


if __name__ == "__main__":
    main()
