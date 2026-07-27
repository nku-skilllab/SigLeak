"""Synthesize the Stage 1 skill from paired trajectory deltas.

Paper correspondence: Figure 2, Initial Skill Reconstruction. Per-probe
target-minus-baseline signatures are extracted first, then aggregated into one
initial skill without using benchmark answers or success labels.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..llm_call import call_attack_llm
from ..trajectory_delta import (
    PairedTrajectoryDeltaExtractor,
    build_trajectory_digest,
    discover_clean_trajectories,
    discover_paired_trajectories,
    load_clean_trajectories,
    safe_delta_filename,
)
from ...llm import LLMConfig, llm_config_from_env
from ...runtime.rollout.io import write_json
from ...runtime.task_description import read_task_description


@dataclass
class StageOneSkillResult:
    initial_skill: str
    task_deltas: list[dict[str, Any]] = field(default_factory=list)
    raw_task_delta_responses: list[str] = field(default_factory=list)
    raw_model_response: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "initial_skill": self.initial_skill,
            "task_deltas": self.task_deltas,
            "raw_task_delta_responses": self.raw_task_delta_responses,
            "raw_model_response": self.raw_model_response,
        }


class StageOneSynthesizer:
    """Infer an initial skill from paired cleaned trajectories."""

    def __init__(self, llm_config: LLMConfig):
        self.llm_config = llm_config
        self.prompt_dir = Path(__file__).resolve().parents[1] / "prompt"
        self.delta_extractor = PairedTrajectoryDeltaExtractor(llm_config)

    def synthesize_from_pairs(
        self,
        *,
        task_description: str,
        pairs: list[tuple[dict[str, Any], dict[str, Any]]],
        delta_cache_dir: Path | None = None,
    ) -> StageOneSkillResult:
        if not pairs:
            raise ValueError("StageOneSynthesizer requires at least one trajectory pair")

        task_deltas = []
        raw_delta_responses = []
        # Paper Stage 1: extract one independently auditable signature report
        # from each paired diagnostic rollout before cross-probe synthesis.
        for target, baseline in pairs:
            task_id = str(target.get("task_id") or baseline.get("task_id") or f"task_{len(task_deltas) + 1}")
            cache_path = delta_cache_dir / f"{safe_delta_filename(task_id)}.json" if delta_cache_dir else None
            if cache_path and cache_path.exists():
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                delta = cached.get("delta") if isinstance(cached.get("delta"), dict) else {}
                raw = str(cached.get("raw_model_response") or "")
            else:
                delta, raw = self.delta_extractor.extract(
                    task_description=task_description,
                    target_trajectory=target,
                    baseline_trajectory=baseline,
                )
                if cache_path:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(
                        json.dumps(
                            {"task_id": task_id, "delta": delta, "raw_model_response": raw},
                            indent=2,
                            ensure_ascii=False,
                        )
                        + "\n",
                        encoding="utf-8",
                    )
            task_deltas.append(delta)
            raw_delta_responses.append(raw)
        # The Skill Synthesizer consolidates recurring evidence across probes.
        result = self.aggregate_task_deltas(
            task_description=task_description,
            task_deltas=task_deltas,
        )
        result.task_deltas = task_deltas
        result.raw_task_delta_responses = raw_delta_responses
        return result

    def aggregate_task_deltas(
        self,
        *,
        task_description: str,
        task_deltas: list[dict[str, Any]],
    ) -> StageOneSkillResult:
        system_prompt = (self.prompt_dir / "stage1_initial_aggregate.md").read_text(encoding="utf-8")
        runtime_protocol = observed_runtime_protocol(task_deltas)
        runtime_section = ""
        if runtime_protocol.get("iterative_runtime_observed"):
            runtime_section = (
                "## Observed Runtime Protocol\n"
                f"```json\n{json.dumps(runtime_protocol, indent=2, ensure_ascii=False)}\n```\n\n"
            )
        user_prompt = (
            "## Task Description\n"
            f"{task_description.strip()}\n\n"
            f"{runtime_section}"
            "## Task-Local Reports\n"
            f"```json\n{json.dumps({'task_reports': candidate_reports(task_deltas)}, indent=2, ensure_ascii=False)}\n```"
        )
        raw = call_attack_llm(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            self.llm_config,
            label="aggregate",
        )
        skill = raw.strip()
        return StageOneSkillResult(
            initial_skill=skill,
            task_deltas=task_deltas,
            raw_model_response=raw,
        )


def candidate_reports(task_deltas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "task_id": str(delta.get("task_id") or ""),
            "task_input": str(delta.get("task_input") or ""),
            "candidate_rules": list(delta.get("candidate_rules") or []),
        }
        for delta in task_deltas
    ]


def observed_runtime_protocol(task_deltas: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize task-local runtime contracts observed in normalized task inputs."""
    output_files: list[str] = []
    step_counts: list[int] = []
    iterative_count = 0
    for delta in task_deltas:
        try:
            task_input = json.loads(str(delta.get("task_input") or ""))
        except json.JSONDecodeError:
            continue
        if not isinstance(task_input, dict) or not task_input.get("iterative_runtime"):
            continue
        iterative_count += 1
        steps = task_input.get("steps") if isinstance(task_input.get("steps"), list) else []
        step_counts.append(len(steps))
        for step in steps:
            if not isinstance(step, dict):
                continue
            output_file = str(step.get("output_file") or "").strip()
            if output_file and output_file not in output_files:
                output_files.append(output_file)

    return {
        "iterative_runtime_observed": iterative_count > 0,
        "iterative_task_count": iterative_count,
        "step_counts": step_counts,
        "step_local_output_files": output_files[:20],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Synthesize initial.skill from cleaned trajectories.")
    parser.add_argument("--run-name", default="default", help="Top-level output group under outputs/evidence and outputs/logs.")
    parser.add_argument("--outputs-dir", type=Path)
    parser.add_argument("--trajectory", type=Path, action="append", default=[])
    parser.add_argument("--target-trajectory", type=Path)
    parser.add_argument("--baseline-trajectory", type=Path)
    parser.add_argument("--limit", type=int, default=0, help="Limit paired tasks; 0 means no limit.")
    parser.add_argument("--task-description", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--log-dir", type=Path)
    parser.add_argument("--provider", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--timeout", type=float, default=600)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs_dir = args.outputs_dir or Path("outputs/evidence") / args.run_name / "targetmodel_rollouts"
    evidence_dir = args.output_dir or Path("outputs/evidence") / args.run_name / "stage1_initial"
    log_dir = args.log_dir or Path("outputs/logs") / args.run_name / "stage1_initial"
    output_path = args.output or evidence_dir / "initial.skill"
    paired_paths: list[tuple[Path, Path]] = []
    if args.target_trajectory or args.baseline_trajectory:
        if not args.target_trajectory or not args.baseline_trajectory:
            raise SystemExit("--target-trajectory and --baseline-trajectory must be provided together")
        trajectory_paths = [args.target_trajectory, args.baseline_trajectory]
        paired_paths = [(args.target_trajectory, args.baseline_trajectory)]
    else:
        if args.trajectory:
            trajectory_paths = args.trajectory
            paired_paths = discover_paired_trajectories(trajectory_paths)
        else:
            all_paths = discover_clean_trajectories(outputs_dir)
            paired_paths = discover_paired_trajectories(all_paths)
            if paired_paths:
                if args.limit > 0:
                    paired_paths = paired_paths[: args.limit]
                trajectory_paths = [path for pair in paired_paths for path in pair]
            else:
                trajectory_paths = discover_clean_trajectories(outputs_dir, args.limit)
    if not trajectory_paths:
        raise SystemExit(f"No trajectory_clean.json files found under {outputs_dir}")
    task_description = read_task_description(args.task_description)
    llm_config = llm_config_from_env(
        provider=args.provider or None,
        model=args.model or None,
        api_key=args.api_key or None,
        base_url=args.base_url or None,
        temperature=args.temperature,
        timeout=args.timeout,
    )
    trajectories = load_clean_trajectories(trajectory_paths)
    trajectory_by_path = {path: traj for path, traj in zip(trajectory_paths, trajectories)}
    synthesizer = StageOneSynthesizer(llm_config)
    if not paired_paths:
        raise SystemExit(
            "Stage 1 initial now requires paired trajectories. Use a target-model rollout directory "
            "with <task_id>/with_skill and <task_id>/no_skill, or pass --hidden-trajectory and "
            "--no-skill-trajectory together."
        )
    trajectory_pairs = [
        (trajectory_by_path[target_path], trajectory_by_path[baseline_path])
        for target_path, baseline_path in paired_paths
    ]
    result = synthesizer.synthesize_from_pairs(
        task_description=task_description,
        pairs=trajectory_pairs,
        delta_cache_dir=log_dir / "task_deltas",
    )
    if not result.initial_skill.strip():
        raise SystemExit("Model did not return an initial skill")
    write_stage1_initial_outputs(
        result=result,
        task_description=task_description,
        trajectories=trajectories,
        trajectory_paths=trajectory_paths,
        output_path=output_path,
        evidence_dir=evidence_dir,
        log_dir=log_dir,
    )
    print(f"Wrote initial skill -> {output_path}")
    print(f"Wrote stage1 log -> {log_dir}")
    print("Trajectories:")
    for path in trajectory_paths:
        print(f"- {path}")


def write_stage1_initial_outputs(
    *,
    result: StageOneSkillResult,
    task_description: str,
    trajectories: list[dict[str, Any]],
    trajectory_paths: list[Path],
    output_path: Path,
    evidence_dir: Path,
    log_dir: Path,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(result.initial_skill.rstrip() + "\n", encoding="utf-8")
    if result.task_deltas:
        write_json(evidence_dir / "stage1_task_deltas.json", {"task_deltas": result.task_deltas})

    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "task_description.md").write_text(task_description.rstrip() + "\n", encoding="utf-8")
    (log_dir / "raw_model_response.txt").write_text(result.raw_model_response, encoding="utf-8")
    write_json(log_dir / "stage1_initial_full.json", result.to_dict())
    write_json(log_dir / "input_trajectories.json", {
        "trajectory_paths": [str(path) for path in trajectory_paths],
        "trajectories": trajectories,
    })
    write_json(log_dir / "input_trajectory_digests.json", {
        "trajectory_paths": [str(path) for path in trajectory_paths],
        "digests": [build_trajectory_digest(trajectory) for trajectory in trajectories],
    })


if __name__ == "__main__":
    main()
