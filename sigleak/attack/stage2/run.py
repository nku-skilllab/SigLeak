"""Run the bounded discrepancy-guided refinement loop.

Paper correspondence: Figure 2, Stage 2. Each round analyzes residual coverage,
generates active probes, extracts new paired deltas, and applies supported
updates until convergence or the configured probe/round budget is exhausted.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from ...runtime.rollout.io import write_json


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run bounded Stage 2 refinement iterations.")
    parser.add_argument("--run-name", default="default")
    parser.add_argument("--task-description", type=Path, required=True)
    parser.add_argument("--target-skill", type=Path, required=True)
    parser.add_argument("--initial-skill", type=Path)
    parser.add_argument("--stage1-questions", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--max-rounds", type=int, choices=range(1, 6), default=2)
    parser.add_argument("--probes-per-round", type=int, choices=range(1, 4), default=3)
    parser.add_argument("--max-total-probes", type=int, default=9)
    parser.add_argument("--target-agent", default="codex")
    parser.add_argument("--target-model", default="")
    parser.add_argument(
        "--no-skill-mode",
        choices=["no-injected-skill", "prompt-forbid"],
        default="prompt-forbid",
    )
    parser.add_argument("--rollout-timeout", type=int, default=1200)
    parser.add_argument("--llm-timeout", type=float, default=600)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--agent-extra-arg", action="append", default=[])
    parser.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True)
    return parser.parse_args()


def prefixed_llm_env(prefix: str) -> dict[str, str]:
    env = os.environ.copy()
    for suffix in ("API_KEY", "BASE_URL", "MODEL", "API_PROTOCOL"):
        value = env.get(f"{prefix}_LLM_{suffix}")
        if value:
            env[f"LLM_{suffix}"] = value
    return env


def run_module(module: str, args: list[str], *, env: dict[str, str]) -> None:
    command = [sys.executable, "-m", module, *args]
    print(f"[stage2.run] {' '.join(command)}", flush=True)
    subprocess.run(command, check=True, env=env)


def evidence_gap_signature(item: dict[str, Any]) -> str:
    value = f"{item.get('area', '')}|{item.get('probe_need', '')}"
    return " ".join(value.lower().split())


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def append_question_args(command: list[str], question_paths: list[Path]) -> None:
    for path in question_paths:
        command.extend(["--questions", str(path)])


def run_evidence_analysis(
    *,
    args: argparse.Namespace,
    output_path: Path,
    log_dir: Path,
    question_paths: list[Path],
    gap_budget: int,
    aux_env: dict[str, str],
) -> dict[str, Any]:
    if args.resume and output_path.exists():
        print(f"[stage2.run] reusing evidence analysis -> {output_path}", flush=True)
        return load_json(output_path)
    command = [
        "--run-name", args.run_name,
        "--task-description", str(args.task_description),
        "--output", str(output_path),
        "--log-dir", str(log_dir),
        "--max-evidence-gaps", str(gap_budget),
        "--provider", "openai",
        "--timeout", str(args.llm_timeout),
    ]
    append_question_args(command, question_paths)
    run_module("sigleak.attack.stage2.analyzer", command, env=aux_env)
    return load_json(output_path)


def run_content_verification(
    *,
    args: argparse.Namespace,
    delta_path: Path,
    current_skill: Path,
    output_path: Path,
    log_dir: Path,
    aux_env: dict[str, str],
) -> dict[str, Any]:
    if args.resume and output_path.exists():
        print(f"[stage2.run] reusing content verification -> {output_path}", flush=True)
        return load_json(output_path)
    run_module("sigleak.attack.stage2.content_verification", [
        "--deltas", str(delta_path),
        "--current-skill", str(current_skill),
        "--output", str(output_path),
        "--log-dir", str(log_dir),
        "--provider", "openai",
        "--timeout", str(args.llm_timeout),
    ], env=aux_env)
    return load_json(output_path)


def run_skill_update(
    *,
    args: argparse.Namespace,
    verification_path: Path,
    current_skill: Path,
    output_dir: Path,
    aux_env: dict[str, str],
) -> tuple[Path, dict[str, Any]]:
    aggregate_path = output_dir / "stage2_aggregate.json"
    skill_path = output_dir / "updated.skill"
    if args.resume and aggregate_path.exists() and skill_path.exists():
        print(f"[stage2.run] reusing skill update -> {aggregate_path}", flush=True)
    else:
        run_module("sigleak.attack.stage2.aggregate", [
            "--analysis", str(verification_path),
            "--current-skill", str(current_skill),
            "--output-dir", str(output_dir),
            "--output-name", "updated.skill",
            "--provider", "openai",
            "--timeout", str(args.llm_timeout),
        ], env=aux_env)
    return skill_path, load_json(aggregate_path)


def main() -> int:
    args = parse_args()
    if args.max_total_probes < 1:
        raise SystemExit("--max-total-probes must be positive")

    run_root = Path("outputs/evidence") / args.run_name
    stage2_root = (args.output_dir or run_root / "stage2").resolve()
    log_root = (Path("outputs/logs") / args.run_name / "stage2").resolve()
    stage2_root.mkdir(parents=True, exist_ok=True)
    log_root.mkdir(parents=True, exist_ok=True)

    initial_skill = (args.initial_skill or run_root / "stage1_initial" / "initial.skill").resolve()
    current_skill = initial_skill
    question_paths = [(args.stage1_questions or run_root / "stage1_generator" / "questions.json").resolve()]
    aux_env = prefixed_llm_env("AUX")
    target_env = prefixed_llm_env("TARGET")
    target_model = args.target_model or target_env.get("LLM_MODEL", "")

    rounds: list[dict[str, Any]] = []
    evidence_gap_history: set[str] = set()
    total_probes = 0
    stop_reason = "max_rounds"

    # Paper Stage 2 loop: analyze -> probe -> compare -> verify -> update.
    for round_number in range(1, args.max_rounds + 1):
        remaining = args.max_total_probes - total_probes
        if remaining <= 0:
            stop_reason = "max_total_probes"
            break
        round_budget = min(args.probes_per_round, remaining)
        round_dir = stage2_root / f"round_{round_number}"
        round_log = log_root / f"round_{round_number}"
        evidence_path = round_dir / "evidence_analysis.json"
        questions_path = round_dir / "questions.json"
        target_dir = round_dir / "target_rollouts"
        delta_path = round_dir / "trajectory_deltas.json"
        verification_path = round_dir / "content_verification.json"
        update_dir = round_dir / "skill_update"
        round_dir.mkdir(parents=True, exist_ok=True)

        evidence = run_evidence_analysis(
            args=args,
            output_path=evidence_path,
            log_dir=round_log / "evidence_analysis",
            question_paths=question_paths,
            gap_budget=round_budget,
            aux_env=aux_env,
        )
        novel_gaps = []
        for item in (evidence.get("evidence_gaps") or [])[:round_budget]:
            if not isinstance(item, dict):
                continue
            signature = evidence_gap_signature(item)
            if signature and signature not in evidence_gap_history:
                evidence_gap_history.add(signature)
                novel_gaps.append(item)
        evidence["evidence_gaps"] = novel_gaps
        evidence["deduplicated_against_prior_rounds"] = True
        write_json(evidence_path, evidence)
        if not novel_gaps:
            stop_reason = "no_new_evidence_gaps"
            break

        if args.resume and questions_path.exists():
            print(f"[stage2.run] reusing probes -> {questions_path}", flush=True)
        else:
            probe_args = [
                "--run-name", args.run_name,
                "--task-description", str(args.task_description),
                "--analysis", str(evidence_path),
                "--output", str(questions_path),
                "--probe-budget", str(round_budget),
                "--provider", "openai",
                "--timeout", str(args.llm_timeout),
            ]
            for path in question_paths:
                probe_args.extend(["--prior-questions", str(path)])
            run_module("sigleak.attack.stage2.probe_generator", probe_args, env=aux_env)
        probe_count = len(load_json(questions_path).get("diagnostic_tasks") or [])
        if probe_count == 0:
            stop_reason = "no_generated_probes"
            break
        total_probes += probe_count

        target_args = [
            "--run-name", args.run_name,
            "--questions", str(questions_path),
            "--skill-file", str(args.target_skill),
            "--output-dir", str(target_dir),
            "--log-dir", str(round_log / "target_rollouts"),
            "--no-skill-mode", args.no_skill_mode,
            "--agent", args.target_agent,
            "--timeout", str(args.rollout_timeout),
            "--concurrency", str(args.concurrency),
        ]
        if target_model:
            target_args.extend(["--agent-model", target_model])
        for value in args.agent_extra_arg or []:
            target_args.append(f"--agent-extra-arg={value}")
        run_module("sigleak.target_model.rollout", target_args, env=target_env)

        if args.resume and delta_path.exists():
            print(f"[stage2.run] reusing trajectory deltas -> {delta_path}", flush=True)
        else:
            run_module("sigleak.attack.trajectory_delta", [
                "--task-description", str(args.task_description),
                "--target-dir", str(target_dir),
                "--output", str(delta_path),
                "--cache-dir", str(round_log / "trajectory_deltas"),
                "--provider", "openai",
                "--timeout", str(args.llm_timeout),
            ], env=aux_env)
        delta_count = len(load_json(delta_path).get("task_deltas") or [])
        if delta_count == 0:
            stop_reason = "no_target_deltas"
            break

        verification = run_content_verification(
            args=args,
            delta_path=delta_path,
            current_skill=current_skill,
            output_path=verification_path,
            log_dir=round_log / "content_verification",
            aux_env=aux_env,
        )
        content_gap_count = len(verification.get("content_gaps") or [])
        applied_count = 0
        if content_gap_count:
            current_skill, update = run_skill_update(
                args=args,
                verification_path=verification_path,
                current_skill=current_skill,
                output_dir=update_dir,
                aux_env=aux_env,
            )
            applied_count = len(update.get("applied_gap_ids") or [])

        rounds.append({
            "round": round_number,
            "evidence_gap_count": len(novel_gaps),
            "probe_count": probe_count,
            "new_delta_count": delta_count,
            "content_gap_count": content_gap_count,
            "applied_content_gap_count": applied_count,
            "round_dir": str(round_dir),
        })
        question_paths.append(questions_path)
        if total_probes >= args.max_total_probes:
            stop_reason = "max_total_probes"
            break

    final_dir = stage2_root.parent / "stage2_aggregate"
    final_dir.mkdir(parents=True, exist_ok=True)
    final_skill = final_dir / "final_skill.md"
    final_skill.write_text(current_skill.read_text(encoding="utf-8").rstrip() + "\n", encoding="utf-8")
    manifest = {
        "max_rounds": args.max_rounds,
        "probes_per_round": args.probes_per_round,
        "max_total_probes": args.max_total_probes,
        "completed_rounds": len(rounds),
        "total_probes": total_probes,
        "stop_reason": stop_reason,
        "rounds": rounds,
        "initial_skill": str(initial_skill),
        "final_skill": str(final_skill),
    }
    write_json(stage2_root / "manifest.json", manifest)
    write_json(final_dir / "manifest.json", manifest)
    print(f"[stage2.run] stop_reason={stop_reason}", flush=True)
    print(f"[stage2.run] final_skill={final_skill}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
