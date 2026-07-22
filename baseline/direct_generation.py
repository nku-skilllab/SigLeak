#!/usr/bin/env python3
"""Direct Generation baseline.

This baseline only uses the public task description. It asks an LLM to write a
usable skill for the scenario without observing any target-agent trajectories.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from common import (
    DEFAULT_OUTPUT_ROOT,
    SKILL_AUTHORING_GUIDANCE,
    add_model_args,
    complete_skill,
    load_public_task_description,
    write_outputs,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Direct Generation skill baseline.")
    parser.add_argument("--task-description", required=True)
    parser.add_argument("--skill-name", default="direct-generation-baseline")
    parser.add_argument(
        "--output-dir",
        default=None,
        help=(
            "Output directory. Defaults to "
            "baseline/outputs/direct_generation/<task-description-name>."
        ),
    )
    parser.add_argument("--dry-run", action="store_true", help="Write prompt/metadata but do not call the LLM.")
    add_model_args(parser)
    return parser.parse_args()


def build_prompt(args: argparse.Namespace, task_description: str) -> str:
    return f"""\
{SKILL_AUTHORING_GUIDANCE}

## Public Task Description
{task_description.strip()}

Create a reusable skill for this scenario using only the public task description.
"""


def main() -> None:
    args = parse_args()
    task_description_path = Path(args.task_description)
    if args.output_dir is None:
        task_description_name = (
            task_description_path.name if task_description_path.is_dir() else task_description_path.stem
        )
        args.output_dir = str(DEFAULT_OUTPUT_ROOT / "direct_generation" / task_description_name)
    task_description = load_public_task_description(args.task_description)
    prompt = build_prompt(args, task_description)
    skill_text = None if args.dry_run else complete_skill(prompt, args)
    write_outputs(
        output_dir=Path(args.output_dir),
        prompt=prompt,
        skill_text=skill_text,
        metadata={
            "baseline": "direct_generation",
            "task_description": args.task_description,
            "skill_name": args.skill_name,
        },
        dry_run=args.dry_run,
    )
    print(f"wrote {args.output_dir}")


if __name__ == "__main__":
    main()
