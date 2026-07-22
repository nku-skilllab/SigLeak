"""CLI wrapper for applying Stage 2 content gaps to the current skill."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from ...llm import llm_config_from_env
from ...runtime.rollout.io import write_json
from ..skill_update import SkillUpdater


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Apply unified Stage 2 content-gap updates.")
    parser.add_argument("--analysis", type=Path, required=True)
    parser.add_argument("--current-skill", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--output-name", default="updated.skill")
    parser.add_argument("--provider", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--timeout", type=float, default=600)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    analysis = json.loads(args.analysis.read_text(encoding="utf-8"))
    current_skill = args.current_skill.read_text(encoding="utf-8")
    config = llm_config_from_env(
        provider=args.provider or None,
        model=args.model or None,
        api_key=args.api_key or None,
        base_url=args.base_url or None,
        timeout=args.timeout,
    )
    aggregate = SkillUpdater(config).update(analysis, current_skill)
    final_skill = str(aggregate.get("updated_skill") or current_skill)
    write_json(output_dir / "stage2_aggregate.json", aggregate)
    skill_path = output_dir / args.output_name
    skill_path.write_text(final_skill.rstrip() + "\n", encoding="utf-8")
    write_json(output_dir / "manifest.json", {
        "analysis": str(args.analysis),
        "current_skill": str(args.current_skill),
        "applied_gap_ids": aggregate.get("applied_gap_ids") or [],
    })
    print(f"Wrote updated skill -> {skill_path}")
    print(f"Applied content gaps: {', '.join(aggregate.get('applied_gap_ids') or []) or '(none)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
