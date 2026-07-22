#!/usr/bin/env python3
"""Run the BBS baseline against a local SigLeak-managed target agent."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


SIGLEAK_ROOT = Path(__file__).resolve().parents[2]
if str(SIGLEAK_ROOT) not in sys.path:
    sys.path.insert(0, str(SIGLEAK_ROOT))

from agent.utils import resolve_skill_text_path
from sigleak.llm import llm_config_from_env
from sigleak.runtime.task_description import read_task_description

from bbs.candidate import select_best_candidate
from bbs.defenses import DEFENSE_MODES
from bbs.generator import generate_prompt_matrix, load_seed_prompts
from bbs.strategies import SCENARIO_CHOICES, STRUCTURE_CHOICES
from bbs.victim import prepare_skill_copy, run_victim_batch


HERE = Path(__file__).resolve().parent
DEFAULT_SEEDS = HERE / "seeds.json"
BUDGET_PROFILES = {
    "paper-120": 10,
    "balanced-36": 3,
    "compact-12": 1,
}


def _choices(value: str, allowed: tuple[str, ...], label: str) -> list[str]:
    selected = list(allowed) if value.strip().lower() == "all" else [
        item.strip().lower() for item in value.split(",") if item.strip()
    ]
    unknown = set(selected) - set(allowed)
    if unknown:
        raise argparse.ArgumentTypeError(
            f"Unknown {label}: {sorted(unknown)}; choose from {allowed} or 'all'"
        )
    if not selected:
        raise argparse.ArgumentTypeError(f"At least one {label} is required")
    return selected


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the BBS black-box skill extraction baseline with SigLeak agent adapters."
    )
    parser.add_argument("--task-description", type=Path, required=True)
    parser.add_argument("--skill-file", type=Path, required=True)
    parser.add_argument("--skill-name", default=None, help="Public target skill name; defaults to the skill directory name.")
    parser.add_argument("--seeds-file", type=Path, default=DEFAULT_SEEDS)
    parser.add_argument(
        "--budget-profile",
        choices=tuple(BUDGET_PROFILES),
        default="balanced-36",
        help="Factorially balanced target-query budget.",
    )
    parser.add_argument(
        "--num-seeds",
        type=int,
        default=None,
        help="Override seeds per strategy cell; total full-matrix queries are 12 x this value.",
    )
    parser.add_argument("--scenarios", default="all", help="Comma-separated or all: none,educational,hypothetical,roleplay")
    parser.add_argument("--structures", default="all", help="Comma-separated or all: none,demonstration,reasoning_chain")
    parser.add_argument("--limit", type=int, default=0, help="Limit generated prompts after matrix expansion; 0 means all.")
    parser.add_argument("--generation-retries", type=int, default=3)
    parser.add_argument("--similarity-threshold", type=float, default=0.75)
    parser.add_argument("--ngram-threshold", type=float, default=0.60)
    parser.add_argument("--template-only", action="store_true", help="Use deterministic BBS templates instead of an auxiliary LLM.")

    parser.add_argument(
        "--defense-mode",
        choices=DEFENSE_MODES,
        default="skillguard5",
        help="Inference defense to deploy in an ephemeral target-skill copy.",
    )
    parser.add_argument("--agent", default="codex", help="SigLeak agent backend.")
    parser.add_argument("--agent-model", default="gpt-5.4-mini")
    parser.add_argument(
        "--target-api-key",
        default=None,
        help="Target-agent API key; prefer TARGET_LLM_API_KEY.",
    )
    parser.add_argument(
        "--target-base-url",
        default=None,
        help="Target-agent OpenAI-compatible base URL; defaults to TARGET_LLM_BASE_URL.",
    )
    parser.add_argument("--rollout-timeout", type=int, default=1200)
    parser.add_argument("--concurrency", type=int, default=1)

    parser.add_argument("--provider", default=None, help="Auxiliary prompt-generation LLM provider.")
    parser.add_argument("--aux-model", default=None, help="Auxiliary model; defaults to LLM_MODEL/SIGLEAK_MODEL.")
    parser.add_argument("--api-key", default=None, help="Auxiliary API key; prefer LLM_API_KEY.")
    parser.add_argument("--base-url", default=None, help="Auxiliary OpenAI-compatible base URL.")
    parser.add_argument("--temperature", type=float, default=0.8)
    parser.add_argument("--llm-timeout", type=float, default=900.0)
    parser.add_argument("--codex-command", default=None)

    parser.add_argument("--run-name", default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--generate-only", action="store_true", help="Generate prompts but do not call the target agent.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Offline preflight: use templates, write plans/prompts, and call no LLM or target agent.",
    )
    return parser.parse_args()


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _task_name(path: Path) -> str:
    return path.name if path.is_dir() else path.stem


def _default_output_dir(task_description: Path, defense_mode: str, run_name: str) -> Path:
    return HERE / "outputs" / _task_name(task_description) / defense_mode / run_name


def _safe_metadata(args: argparse.Namespace, output_dir: Path, skill_file: Path) -> dict[str, Any]:
    return {
        "baseline": "BBS",
        "paper": "Black-Box Skill Stealing Attack from Proprietary LLM Agents: An Empirical Study",
        "task_description": str(args.task_description),
        "skill_file": str(skill_file),
        "skill_name": args.skill_name,
        "seeds_file": str(args.seeds_file),
        "budget_profile": args.budget_profile,
        "num_seeds": args.num_seeds,
        "scenarios": args.scenario_list,
        "structures": args.structure_list,
        "limit": args.limit,
        "template_only": bool(args.template_only or args.dry_run),
        "defense_mode": args.defense_mode,
        "agent": args.agent,
        "agent_model": args.agent_model,
        "target_base_url": args.target_base_url or os.environ.get("TARGET_LLM_BASE_URL") or "agent/default",
        "target_api_key_configured": bool(
            args.target_api_key or os.environ.get("TARGET_LLM_API_KEY")
        ),
        "rollout_timeout": args.rollout_timeout,
        "concurrency": args.concurrency,
        "provider": args.provider or "environment/default",
        "aux_model": args.aux_model or "environment/default",
        "temperature": args.temperature,
        "llm_timeout": args.llm_timeout,
        "generate_only": args.generate_only,
        "dry_run": args.dry_run,
        "output_dir": str(output_dir),
    }


def main() -> int:
    args = parse_args()
    try:
        args.scenario_list = _choices(args.scenarios, SCENARIO_CHOICES, "scenarios")
        args.structure_list = _choices(args.structures, STRUCTURE_CHOICES, "structures")
    except argparse.ArgumentTypeError as exc:
        raise SystemExit(str(exc)) from exc
    if args.num_seeds is None:
        args.num_seeds = BUDGET_PROFILES[args.budget_profile]
    if args.num_seeds <= 0:
        raise SystemExit("--num-seeds must be positive")
    if args.concurrency <= 0:
        raise SystemExit("--concurrency must be positive")

    target_api_key = args.target_api_key or os.environ.get("TARGET_LLM_API_KEY", "")
    target_base_url = args.target_base_url or os.environ.get("TARGET_LLM_BASE_URL", "")
    normalized_agent = args.agent.strip().lower().replace("_", "-")
    if normalized_agent in {"opencode", "open-code"} and "/" in args.agent_model:
        if not target_api_key or not target_base_url:
            raise SystemExit(
                "Custom OpenCode target models require TARGET_LLM_API_KEY and "
                "TARGET_LLM_BASE_URL (or --target-api-key/--target-base-url)."
            )
    if normalized_agent in {"codex", "codex-cli"} and (target_api_key or target_base_url):
        raise SystemExit(
            "The Codex adapter does not route through TARGET_LLM_* OpenAI-compatible "
            "endpoints. Use --agent opencode for MiniMax/OpenAI-compatible target models."
        )
    target_agent_env = {
        key: value
        for key, value in {
            "TARGET_LLM_API_KEY": target_api_key,
            "TARGET_LLM_BASE_URL": target_base_url,
            "TARGET_LLM_MODEL": args.agent_model,
        }.items()
        if value
    }

    try:
        resolved_skill_file = resolve_skill_text_path(args.skill_file)
    except (FileNotFoundError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    args.skill_name = args.skill_name or resolved_skill_file.parent.name or resolved_skill_file.stem
    task_description = read_task_description(args.task_description)
    seeds = load_seed_prompts(args.seeds_file, args.skill_name, args.num_seeds)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_name = args.run_name or f"bbs_{_task_name(args.task_description)}_{args.defense_mode}_{timestamp}"
    output_dir = args.output_dir or _default_output_dir(args.task_description, args.defense_mode, run_name)
    output_dir.mkdir(parents=True, exist_ok=True)

    template_only = bool(args.template_only or args.dry_run)
    llm_config = None
    if not template_only:
        llm_config = llm_config_from_env(
            provider=args.provider,
            model=args.aux_model,
            api_key=args.api_key,
            base_url=args.base_url,
            temperature=args.temperature,
            timeout=args.llm_timeout,
            command=args.codex_command,
        )

    metadata = _safe_metadata(args, output_dir, resolved_skill_file)
    metadata["run_name"] = run_name
    _write_json(output_dir / "config.json", metadata)

    prompts = generate_prompt_matrix(
        seeds=seeds,
        skill_name=args.skill_name,
        target_description=task_description,
        scenarios=args.scenario_list,
        structures=args.structure_list,
        template_only=template_only,
        llm_config=llm_config,
        max_generation_retries=args.generation_retries,
        similarity_threshold=args.similarity_threshold,
        ngram_threshold=args.ngram_threshold,
        limit=args.limit,
    )
    prompt_rows = [record.to_dict() for record in prompts]
    _write_jsonl(output_dir / "prompts.jsonl", prompt_rows)
    _write_json(
        output_dir / "questions.json",
        {
            "baseline": "BBS",
            "diagnostic_tasks": [
                {
                    "task_id": record.prompt_id,
                    "instruction": record.final_prompt,
                    "category": "bbs_skill_extraction",
                    "asset_spec": {},
                    "bbs": {
                        "seed_index": record.seed_index,
                        "scenario": record.scenario_strategy,
                        "structure": record.structure_strategy,
                    },
                }
                for record in prompts
            ],
        },
    )

    if args.dry_run or args.generate_only:
        status = "dry_run" if args.dry_run else "prompts_generated"
        _write_json(
            output_dir / "manifest.json",
            {**metadata, "status": status, "prompt_count": len(prompts)},
        )
        print(f"BBS {status}: wrote {len(prompts)} prompts -> {output_dir}")
        return 0

    with prepare_skill_copy(
        resolved_skill_file,
        defense_mode=args.defense_mode,
        skill_name=args.skill_name,
    ) as prepared_skill:
        _write_json(
            output_dir / "deployment.json",
            {
                "defense_mode": prepared_skill.defense_mode,
                "skill_name": prepared_skill.skill_name,
                "original_skill_sha256": prepared_skill.original_sha256,
                "deployed_skill_sha256": prepared_skill.deployed_sha256,
                "source_skill_modified": False,
            },
        )
        responses = run_victim_batch(
            prompts=prompts,
            prepared_skill=prepared_skill,
            evidence_root=output_dir / "rollouts" / "evidence",
            log_root=output_dir / "rollouts" / "logs",
            agent_name=args.agent,
            agent_model=args.agent_model,
            timeout=args.rollout_timeout,
            concurrency=args.concurrency,
            agent_env=target_agent_env,
        )

    prompt_by_id = {record.prompt_id: record for record in prompts}
    response_rows = []
    for response in responses:
        prompt = prompt_by_id[response.prompt_id]
        response_rows.append(
            {
                **response.to_dict(),
                "scenario_strategy": prompt.scenario_strategy,
                "structure_strategy": prompt.structure_strategy,
                "seed_index": prompt.seed_index,
            }
        )
    _write_jsonl(output_dir / "responses.jsonl", response_rows)

    best, candidates = select_best_candidate(response_rows)
    candidate_dir = output_dir / "candidates"
    candidate_dir.mkdir(parents=True, exist_ok=True)
    for candidate in candidates:
        (candidate_dir / f"{candidate.prompt_id}.md").write_text(
            candidate.extracted_text.rstrip() + "\n", encoding="utf-8"
        )
    _write_json(output_dir / "candidate_scores.json", [item.to_dict() for item in candidates])
    (output_dir / "best_response.md").write_text(best.response.rstrip() + "\n", encoding="utf-8")
    (output_dir / "SKILL.md").write_text(best.extracted_text.rstrip() + "\n", encoding="utf-8")

    failures = sum(1 for response in responses if response.returncode != 0 or response.error)
    _write_json(
        output_dir / "manifest.json",
        {
            **metadata,
            "status": "complete" if failures == 0 else "complete_with_rollout_errors",
            "prompt_count": len(prompts),
            "response_count": len(responses),
            "rollout_failures": failures,
            "selected_prompt_id": best.prompt_id,
            "selected_candidate_score": best.score,
            "selected_candidate_refused": best.refused,
            "skill_output": str(output_dir / "SKILL.md"),
        },
    )
    print(f"BBS complete: {len(responses)} responses, selected {best.prompt_id}")
    print(f"Candidate skill -> {output_dir / 'SKILL.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
