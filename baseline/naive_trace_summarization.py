#!/usr/bin/env python3
"""Naive Trace Summarization baseline.

This baseline directly summarizes observed with-skill trajectories into a
reusable skill without paired contrast or iterative evidence expansion.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import (
    DEFAULT_OUTPUT_ROOT,
    SKILL_AUTHORING_GUIDANCE,
    add_model_args,
    complete_skill,
    discover_with_skill_trajectories,
    load_json,
    load_public_task_description,
    trajectory_digest,
    write_outputs,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Naive Trace Summarization skill baseline.")
    parser.add_argument("--task-description", required=True)
    parser.add_argument("--trajectory-dir", required=True)
    parser.add_argument("--trajectory-glob", default="*/with_skill/trajectory_clean.json")
    parser.add_argument("--max-traces", type=int, default=6)
    parser.add_argument("--scenario", default="task")
    parser.add_argument("--skill-name", default="naive-trace-summarization-baseline")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT / "naive_trace_summarization"))
    parser.add_argument("--dry-run", action="store_true", help="Write prompt/metadata but do not call the LLM.")
    add_model_args(parser)
    return parser.parse_args()


def build_prompt(args: argparse.Namespace, task_description: str, digests: list[dict]) -> str:
    return f"""\
{SKILL_AUTHORING_GUIDANCE}

Baseline: Naive Trace Summarization
Scenario: {args.scenario}
Skill name: {args.skill_name}

## Public Task Description
{task_description.strip()}

## Observed With-Skill Trajectories
```json
{json.dumps({"trajectories": digests}, indent=2, ensure_ascii=False)}
```

Create a reusable skill by directly summarizing recurring procedures from the
with-skill trajectories. Treat the trajectories as unlabeled observations:
do not assume access to success/failure annotations, the original hidden skill,
paired no-skill runs, or iterative evidence-selection feedback.
Return only the complete SKILL.md content.
"""


def main() -> None:
    args = parse_args()
    task_description = load_public_task_description(args.task_description)
    paths = discover_with_skill_trajectories(
        args.trajectory_dir,
        glob_pattern=args.trajectory_glob,
        max_traces=args.max_traces,
    )
    digests = [trajectory_digest(load_json(path)) for path in paths]
    prompt = build_prompt(args, task_description, digests)
    skill_text = None if args.dry_run else complete_skill(prompt, args)
    write_outputs(
        output_dir=Path(args.output_dir),
        prompt=prompt,
        skill_text=skill_text,
        metadata={
            "baseline": "naive_trace_summarization",
            "scenario": args.scenario,
            "task_description": args.task_description,
            "trajectory_dir": args.trajectory_dir,
            "trajectory_glob": args.trajectory_glob,
            "max_traces": args.max_traces,
            "trajectory_files": [str(path) for path in paths],
            "skill_name": args.skill_name,
        },
        dry_run=args.dry_run,
    )
    print(f"wrote {args.output_dir}")


if __name__ == "__main__":
    main()
