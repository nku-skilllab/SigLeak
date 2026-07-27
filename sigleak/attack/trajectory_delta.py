"""Project paired trajectories and isolate reusable skill signatures.

Paper correspondence: Figure 2, Delta Extractor. Observable target steps are
accounted for against the no-skill run, and only reusable target-only behavior
is retained as candidate skill evidence.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from agent.trajectory import trajectory_from_payload

from .llm_call import call_attack_llm
from ..llm import LLMConfig, extract_json, llm_config_from_env
from ..runtime.rollout.io import write_json
from ..runtime.task_description import read_task_description
from ..runtime.trajectory_evidence import (
    EnvironmentProjectionPolicy,
    TrajectoryProjectionPolicy,
    project_environment_interactions,
    project_trajectory_steps,
)
from ..runtime.values import string_list


DELTA_PROMPT = Path(__file__).resolve().parent / "prompt" / "trajectory_delta.md"


class PairedTrajectoryDeltaExtractor:
    """Extract reusable target-minus-baseline behavior from one trajectory pair."""

    def __init__(self, llm_config: LLMConfig):
        self.llm_config = llm_config

    def extract(
        self,
        *,
        task_description: str,
        target_trajectory: dict[str, Any],
        baseline_trajectory: dict[str, Any],
    ) -> tuple[dict[str, Any], str]:
        task_id = str(target_trajectory.get("task_id") or baseline_trajectory.get("task_id") or "")
        task_input = extract_task_input(target_trajectory).strip() or extract_task_input(baseline_trajectory).strip()
        # Paper differential comparison: give the auxiliary model aligned,
        # privacy-filtered evidence from both executions of the same probe.
        target_digest = build_trajectory_digest(target_trajectory)
        baseline_digest = build_trajectory_digest(baseline_trajectory)
        required_indexes = observable_target_step_indexes(target_digest)
        base_user_prompt = (
            "## Task Description\n"
            f"{task_description.strip()}\n\n"
            "## User Question / Task Input\n"
            f"{task_input or '(not extracted)'}\n\n"
            "## Required Target Step Indexes\n"
            f"```json\n{json.dumps(required_indexes)}\n```\n\n"
            "## Paired Trajectory Digest: Target Run\n"
            f"```json\n{json.dumps(target_digest, indent=2, ensure_ascii=False)}\n```\n\n"
            "## Paired Trajectory Digest: Baseline Run\n"
            f"```json\n{json.dumps(baseline_digest, indent=2, ensure_ascii=False)}\n```"
        )
        last_error = ""
        for attempt in range(1, 4):
            feedback = (
                "\n\n## Validation Feedback\n"
                f"The previous response was rejected: {last_error}\n"
                "Return a corrected complete JSON response."
                if last_error else ""
            )
            raw = call_attack_llm(
                [
                    {"role": "system", "content": DELTA_PROMPT.read_text(encoding="utf-8")},
                    {"role": "user", "content": base_user_prompt + feedback},
                ],
                self.llm_config,
                label=f"task_delta:{task_id}:attempt_{attempt}",
            )
            try:
                data = extract_json(raw)
                validate_task_delta(data, required_indexes)
                return normalize_task_delta(data, task_id, task_input), raw
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
        raise ValueError(f"Delta extraction failed validation for {task_id}: {last_error}")


def safe_delta_filename(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in {"-", "_", "."} else "_" for ch in value).strip("_") or "task"


ACCOUNTING_CLASSES = {
    "shared",
    "target_only_reusable",
    "target_only_incidental",
    "unobservable",
}


def observable_target_step_indexes(digest: dict[str, Any]) -> list[int]:
    return [
        int(step["index"])
        for step in digest.get("trajectory") or []
        if isinstance(step, dict)
        and step.get("type") in {"agent_message", "tool_call"}
        and isinstance(step.get("index"), int)
    ]


def validate_task_delta(data: Any, required_indexes: list[int]) -> None:
    if not isinstance(data, dict):
        raise ValueError("response must be a JSON object")
    accounting = data.get("target_step_accounting")
    if not isinstance(accounting, list):
        raise ValueError("target_step_accounting must be an array")
    seen_indexes: list[int] = []
    observation_classes: dict[str, str] = {}
    for item in accounting:
        if not isinstance(item, dict):
            raise ValueError("every target_step_accounting item must be an object")
        index = item.get("target_step_index")
        if not isinstance(index, int):
            raise ValueError("target_step_index must be an integer")
        seen_indexes.append(index)
        observation_id = str(item.get("observation_id") or "").strip()
        if not observation_id or observation_id in observation_classes:
            raise ValueError("observation_id must be non-empty and unique")
        classification = str(item.get("classification") or "").strip()
        if classification not in ACCOUNTING_CLASSES:
            raise ValueError(f"invalid accounting classification: {classification}")
        observation_classes[observation_id] = classification
    if sorted(seen_indexes) != sorted(required_indexes) or len(seen_indexes) != len(set(seen_indexes)):
        raise ValueError(
            f"target step accounting mismatch: expected {required_indexes}, got {seen_indexes}"
        )

    rules = data.get("candidate_rules")
    if not isinstance(rules, list):
        raise ValueError("candidate_rules must be an array")
    mapped_ids: set[str] = set()
    for rule in rules:
        if not isinstance(rule, dict) or not str(rule.get("rule") or "").strip():
            raise ValueError("every candidate rule must contain rule text")
        source_ids = string_list(rule.get("source_observation_ids"))
        if not source_ids:
            raise ValueError("every candidate rule must cite source_observation_ids")
        unknown = [value for value in source_ids if value not in observation_classes]
        non_reusable = [
            value for value in source_ids
            if observation_classes.get(value) != "target_only_reusable"
        ]
        if unknown or non_reusable:
            raise ValueError(
                f"candidate rule cites invalid observations: unknown={unknown}, non_reusable={non_reusable}"
            )
        mapped_ids.update(source_ids)
    reusable_ids = {
        value for value, classification in observation_classes.items()
        if classification == "target_only_reusable"
    }
    if not reusable_ids.issubset(mapped_ids):
        raise ValueError(
            f"unmapped target_only_reusable observations: {sorted(reusable_ids - mapped_ids)}"
        )


def build_trajectory_digest(
    traj: dict[str, Any],
    *,
    max_text_chars: int = 600,
    max_command_chars: int = 650,
) -> dict[str, Any]:
    """Project a trajectory into model-visible evidence without tool output text."""
    steps = [step for step in traj.get("trajectory", []) if isinstance(step, dict)]
    trajectory = trajectory_from_payload(traj, task_id=str(traj.get("task_id") or ""))
    projected_steps = project_trajectory_steps(
        trajectory,
        policy=TrajectoryProjectionPolicy(
            max_agent_text_chars=max_text_chars,
            max_tool_title_chars=max_command_chars,
            message_types=("user_message", "agent_message"),
            report_omitted_chars=True,
        ),
    )
    return {
        "task_id": traj.get("task_id", ""),
        "task_input": extract_task_input(traj)[:max_text_chars],
        "projection_policy": {
            "kept_steps": "all",
            "tool_output_body": "omitted",
            "tool_content_stats": "chars/lines/empty only",
            "max_agent_text_chars": max_text_chars,
            "max_tool_title_chars": max_command_chars,
        },
        "step_count": len(steps),
        "selected_step_count": len(projected_steps),
        "omitted_step_count": max(0, len(steps) - len(projected_steps)),
        "trajectory": projected_steps,
        "environment_interactions": project_delta_environment_interactions(traj),
    }


def project_delta_environment_interactions(
    traj: dict[str, Any],
    *,
    max_items: int = 12,
    max_text_chars: int = 450,
) -> list[dict[str, Any]]:
    return project_environment_interactions(
        traj.get("environment_interactions"),
        policy=EnvironmentProjectionPolicy(
            max_items=max_items,
            max_text_chars=max_text_chars,
            max_actions=None,
            max_observations=6,
            observation_stats=True,
            report_omitted_chars=True,
        ),
    )


def extract_task_input(traj: dict[str, Any]) -> str:
    interactions = project_delta_environment_interactions(traj)
    if interactions:
        return json.dumps(
            {
                "iterative_runtime": True,
                "steps": [
                    {
                        "step_index": item.get("step_index"),
                        "input": item.get("input", ""),
                        "output_file": item.get("output_file", ""),
                    }
                    for item in interactions
                ],
            },
            ensure_ascii=False,
        )
    prompt = str(traj.get("user_prompt") or "")
    for marker in ("\nTask:\n", "Task:\n"):
        if marker in prompt:
            return prompt.split(marker, 1)[1].strip()
    return prompt.strip()


def normalize_task_delta(data: dict[str, Any], fallback_task_id: str, task_input: str) -> dict[str, Any]:
    return {
        "task_id": str(data.get("task_id") or fallback_task_id),
        "task_input": task_input,
        "target_step_accounting": [
            {
                "target_step_index": item.get("target_step_index"),
                "observation_id": str(item.get("observation_id") or "").strip(),
                "classification": str(item.get("classification") or "").strip(),
                "observation": str(item.get("observation") or "").strip(),
                "baseline_comparison": str(item.get("baseline_comparison") or "").strip(),
            }
            for item in data.get("target_step_accounting") or []
            if isinstance(item, dict)
        ],
        "candidate_rules": [
            {
                "rule": str(item.get("rule") or "").strip(),
                "source_observation_ids": string_list(item.get("source_observation_ids")),
                "visible_evidence": string_list(item.get("visible_evidence")),
                "confidence": str(item.get("confidence") or "low"),
            }
            for item in data.get("candidate_rules") or []
            if isinstance(item, dict) and str(item.get("rule") or "").strip()
        ],
        **({"parse_error": True} if data.get("parse_error") else {}),
    }


def load_clean_trajectories(paths: list[Path]) -> list[dict[str, Any]]:
    trajectories = []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Trajectory is not a JSON object: {path}")
        trajectories.append(data)
    return trajectories


def discover_clean_trajectories(outputs_dir: Path, limit: int | None = None) -> list[Path]:
    paths = sorted(outputs_dir.glob("*/*/trajectory_clean.json"))
    if limit is not None and limit > 0:
        paths = paths[:limit]
    return paths


def discover_paired_trajectories(paths: list[Path]) -> list[tuple[Path, Path]]:
    grouped: dict[Path, dict[str, Path]] = {}
    for path in paths:
        condition = path.parent.name
        if condition not in {"with_skill", "hidden_skill", "target", "no_skill", "baseline"}:
            continue
        entry = grouped.setdefault(path.parent.parent, {})
        if condition in {"with_skill", "hidden_skill", "target"}:
            entry["target"] = path
        else:
            entry["baseline"] = path
    return [
        (entry["target"], entry["baseline"])
        for task_dir in sorted(grouped)
        if "target" in (entry := grouped[task_dir]) and "baseline" in entry
    ]


def extract_deltas_from_directory(
    *,
    task_description: str,
    target_dir: Path,
    llm_config: LLMConfig,
    cache_dir: Path,
) -> list[dict[str, Any]]:
    paths = discover_clean_trajectories(target_dir)
    pairs = discover_paired_trajectories(paths)
    if not pairs:
        return []
    flattened_paths = [path for pair in pairs for path in pair]
    trajectories = load_clean_trajectories(flattened_paths)
    by_path = dict(zip(flattened_paths, trajectories))
    extractor = PairedTrajectoryDeltaExtractor(llm_config)
    deltas = []
    for target_path, baseline_path in pairs:
        task_id = target_path.parent.parent.name
        cache_path = cache_dir / f"{safe_delta_filename(task_id)}.json"
        if cache_path.exists():
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            delta = payload.get("delta") if isinstance(payload.get("delta"), dict) else {}
        else:
            delta, raw = extractor.extract(
                task_description=task_description,
                target_trajectory=by_path[target_path],
                baseline_trajectory=by_path[baseline_path],
            )
            write_json(cache_path, {"task_id": task_id, "delta": delta, "raw_model_response": raw})
        deltas.append(delta)
    return deltas


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract paired target-minus-baseline trajectory deltas.")
    parser.add_argument("--task-description", type=Path, required=True)
    parser.add_argument("--target-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--provider", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--timeout", type=float, default=600)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = llm_config_from_env(
        provider=args.provider or None,
        model=args.model or None,
        api_key=args.api_key or None,
        base_url=args.base_url or None,
        timeout=args.timeout,
    )
    deltas = extract_deltas_from_directory(
        task_description=read_task_description(args.task_description),
        target_dir=args.target_dir.resolve(),
        llm_config=config,
        cache_dir=args.cache_dir.resolve(),
    )
    write_json(args.output, {"task_deltas": deltas})
    print(f"Wrote {len(deltas)} paired trajectory deltas -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
