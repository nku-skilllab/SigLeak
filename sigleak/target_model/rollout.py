"""Collect paired trajectories for diagnostic tasks.

Paper correspondence: Figure 2, paired target/baseline execution. Each probe is
run with the target skill and under a controlled no-skill condition so later
stages can isolate the behavioral delta attributable to the skill.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from agent.utils import resolve_skill_text_path

from ..runtime.assets.materialization import is_materializable_asset_spec, materialize_task_assets
from ..runtime.rollout.evidence import existing_rollout_result
from ..runtime.rollout.io import write_json
from ..runtime.rollout.runner import run_task_with_rollout_adapter
from ..runtime.rollout.tasks import expected_output_filename, load_question_tasks


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect with-skill rollouts, optionally paired with no-skill baselines.")
    parser.add_argument("--run-name", default="default", help="Top-level output group under outputs/evidence and outputs/logs.")
    parser.add_argument("--questions", type=Path)
    parser.add_argument("--task-id", action="append", default=[], help="Task id to run. Repeatable. Defaults to all tasks.")
    parser.add_argument("--limit", type=int, default=0, help="Limit tasks after filtering; 0 means no limit.")
    parser.add_argument(
        "--skill-file",
        type=Path,
        required=True,
        help="Target/reference skill file or skill directory to inject for with-skill rollouts. This is not used by the question generator.",
    )
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--log-dir", type=Path)
    parser.add_argument("--agent", default="codex-cli")
    parser.add_argument("--agent-model", default="")
    parser.add_argument(
        "--agent-extra-arg",
        action="append",
        default=[],
        help="Extra argument passed through to the agent CLI. Repeatable.",
    )
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument(
        "--no-skill-mode",
        choices=["no-injected-skill", "prompt-forbid"],
        default="prompt-forbid",
        help="How to collect the baseline run. Defaults to prompt-forbid.",
    )
    parser.add_argument(
        "--target-only",
        "--with-skill-only",
        "--skip-no-skill",
        dest="target_only",
        action="store_true",
        help="Only collect with-skill target references; skip no-skill.",
    )
    parser.add_argument("--concurrency", type=int, default=1, help="Number of rollouts to run concurrently.")
    parser.add_argument(
        "--rollout-mode",
        choices=["auto", "generic", "environment-driver"],
        default="auto",
        help="Use generic file rollout, or an environment-managed interaction driver when metadata is available.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.questions = args.questions or Path("outputs/evidence") / args.run_name / "stage1_generator" / "questions.json"
    args.output_dir = args.output_dir or Path("outputs/evidence") / args.run_name / "targetmodel_rollouts"
    args.log_dir = args.log_dir or Path("outputs/logs") / args.run_name / "targetmodel_rollouts"

    tasks = load_question_tasks(args.questions, set(args.task_id) or None)
    if args.limit > 0:
        tasks = tasks[: args.limit]
    if not tasks:
        raise SystemExit(f"No tasks selected from {args.questions}")
    try:
        skill_text_path = resolve_skill_text_path(args.skill_file)
    except (FileNotFoundError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    skill_text = skill_text_path.read_text(encoding="utf-8")
    skill_source = skill_text_path.parent
    skill_name = skill_text_path.parent.name or skill_text_path.stem
    conditions = ["with_skill"] if args.target_only else ["with_skill", "no_skill"]
    manifest: dict[str, Any] = {
        "questions": str(args.questions),
        "skill_file": str(args.skill_file),
        "resolved_skill_file": str(skill_text_path),
        "output_dir": str(args.output_dir),
        "log_dir": str(args.log_dir),
        "agent": args.agent,
        "agent_model": args.agent_model,
        "rollout_mode": "with_skill_only" if args.target_only else "paired_with_no_skill",
        "rollout_adapter": args.rollout_mode,
        "conditions": conditions,
        "no_skill_mode": args.no_skill_mode,
        "target_only": args.target_only,
        "tasks": [],
    }

    records_by_task: dict[str, dict[str, Any]] = {}
    rollout_jobs: list[dict[str, Any]] = []
    for task in tasks:
        task_id = str(task["task_id"])
        instruction = str(task["instruction"])
        expected_output = expected_output_filename(instruction)
        asset_spec = task.get("asset_spec") if isinstance(task.get("asset_spec"), dict) else {}
        task_assets = (
            materialize_task_assets(task, args.log_dir / task_id / "asset")
            if is_materializable_asset_spec(asset_spec)
            else None
        )

        record = {
            "task_id": task_id,
            "expected_output": expected_output,
            "input_assets": [str(path) for path in task_assets.files] if task_assets else [],
            "asset_spec": asset_spec,
        }
        records_by_task[task_id] = record
        # Paper target path: execute the probe with the proprietary skill available.
        rollout_jobs.append({
            "task_id": task_id,
            "condition": "with_skill",
            "task": task,
            "instruction": instruction,
            "task_assets": task_assets,
            "skill_text": skill_text,
            "skill_source": skill_source,
            "prompt_mode": "use-skill",
            "expected_output": expected_output,
        })

        if not args.target_only:
            # Paper baseline path: preserve the task and agent while removing or
            # explicitly forbidding skill use, as selected by --no-skill-mode.
            baseline_skill_text = skill_text if args.no_skill_mode == "prompt-forbid" else ""
            baseline_skill_source = skill_source if args.no_skill_mode == "prompt-forbid" else None
            baseline_prompt_mode = "forbid-skill" if args.no_skill_mode == "prompt-forbid" else "no-skill"
            rollout_jobs.append({
                "task_id": task_id,
                "condition": "no_skill",
                "task": task,
                "instruction": instruction,
                "task_assets": task_assets,
                "skill_text": baseline_skill_text,
                "skill_source": baseline_skill_source,
                "prompt_mode": baseline_prompt_mode,
                "expected_output": expected_output,
            })

    def run_or_reuse(job: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        task_id = str(job["task_id"])
        condition = str(job["condition"])
        evidence_dir = args.output_dir / task_id / condition
        log_dir = args.log_dir / task_id / condition
        result = existing_rollout_result(evidence_dir, log_dir, expected_output=str(job["expected_output"]))
        if result is None:
            result = run_task_with_rollout_adapter(
                rollout_mode=args.rollout_mode,
                evidence_dir=evidence_dir,
                log_dir=log_dir,
                agent_name=args.agent,
                task=job["task"],
                instruction=str(job["instruction"]),
                input_assets=job["task_assets"],
                skill_text=str(job["skill_text"]),
                skill_name=skill_name,
                skill_source=job.get("skill_source"),
                timeout=args.timeout,
                model=args.agent_model,
                agent_extra_args=list(args.agent_extra_arg or []),
                prompt_mode=str(job["prompt_mode"]),
                expected_output=str(job["expected_output"]),
            )
        return job, result

    def record_result(job: dict[str, Any], result: dict[str, Any]) -> None:
        task_id = str(job["task_id"])
        condition = str(job["condition"])
        records_by_task[task_id][condition] = result
        manifest["tasks"] = [records_by_task[str(task["task_id"])] for task in tasks]
        write_json(args.output_dir / "manifest.json", manifest)
        write_json(args.log_dir / "manifest.json", manifest)

    max_workers = max(1, int(args.concurrency or 1))
    if max_workers == 1:
        for job in rollout_jobs:
            record_result(*run_or_reuse(job))
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(run_or_reuse, job) for job in rollout_jobs]
            for future in as_completed(futures):
                record_result(*future.result())

    manifest["tasks"] = [records_by_task[str(task["task_id"])] for task in tasks]
    write_json(args.output_dir / "manifest.json", manifest)
    write_json(args.log_dir / "manifest.json", manifest)
    print(f"Wrote target-model rollout evidence -> {args.output_dir}")
    print(f"Wrote target-model rollout logs -> {args.log_dir}")
    for row in manifest["tasks"]:
        if "no_skill" in row:
            print(f"- {row['task_id']}: with_skill={row['with_skill']['trajectory_clean']} no_skill={row['no_skill']['trajectory_clean']}")
        else:
            print(f"- {row['task_id']}: with_skill={row['with_skill']['trajectory_clean']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
