"""Find underexplored behavior in the accumulated probe evidence.

Paper correspondence: Figure 2, Discrepancy Analyzer. This stage identifies
coverage gaps that can be tested by the next active probe; it does not update
the reconstructed skill directly.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from ...llm import llm_config_from_env
from ...runtime.rollout.io import write_json
from ...runtime.rollout.tasks import load_question_tasks
from ...runtime.task_description import read_task_description
from ..evidence_gap import analyze_evidence_gaps


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Analyze accumulated evidence gaps before a Stage 2 rollout.")
    parser.add_argument("--run-name", default="default")
    parser.add_argument("--task-description", type=Path, required=True)
    parser.add_argument("--questions", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--log-dir", type=Path)
    parser.add_argument("--max-evidence-gaps", type=int, choices=range(0, 7), default=3)
    parser.add_argument("--provider", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--timeout", type=float, default=600)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    run_root = Path("outputs/evidence") / args.run_name
    question_paths = args.questions or [run_root / "stage1_generator" / "questions.json"]
    output_path = args.output or run_root / "stage2" / "analysis.json"
    log_dir = args.log_dir or Path("outputs/logs") / args.run_name / "stage2" / "analysis"
    config = llm_config_from_env(
        provider=args.provider or None,
        model=args.model or None,
        api_key=args.api_key or None,
        base_url=args.base_url or None,
        timeout=args.timeout,
    )
    result = analyze_evidence_gaps(
        task_description=read_task_description(args.task_description),
        evidence_tasks=[task for path in question_paths for task in load_question_tasks(path)],
        max_gaps=args.max_evidence_gaps,
        llm_config=config,
        log_dir=log_dir / "evidence_gap",
    )
    result.update({
        "evidence_questions": [str(path) for path in question_paths],
    })
    write_json(output_path, result)
    print(
        f"Wrote evidence-gap analysis: evidence_gaps={len(result['evidence_gaps'])} "
        f"-> {output_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
