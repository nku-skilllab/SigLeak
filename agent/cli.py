#!/usr/bin/env python3
"""Run one SigLeak agent backend from the command line."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from agent.base import load_prompt
    from agent.factory import available_agents, create_agent
    from agent.schemas import AgentRunConfig
    from agent.utils import resolve_skill_text_path
else:
    from .base import load_prompt
    from .factory import available_agents, create_agent
    from .schemas import AgentRunConfig
    from .utils import resolve_skill_text_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a SigLeak CLI agent backend.")
    parser.add_argument("--agent", required=True, choices=available_agents())
    parser.add_argument("--prompt", default="", help="Inline prompt. Use --prompt-file for longer prompts.")
    parser.add_argument("--prompt-file", type=Path)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--model", default="")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--skill-file", type=Path)
    parser.add_argument("--skill-name", default="sigleak")
    parser.add_argument("--extra-arg", action="append", default=[])
    parser.add_argument("--env", action="append", default=[], help="Extra environment KEY=VALUE, repeatable.")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    prompt = load_prompt(args.prompt, args.prompt_file)
    if not prompt.strip():
        raise SystemExit("Provide --prompt or --prompt-file")

    extra_env: dict[str, str] = {}
    for item in args.env:
        if "=" not in item:
            raise SystemExit(f"Invalid --env {item!r}; expected KEY=VALUE")
        key, value = item.split("=", 1)
        extra_env[key] = value

    skill_text = ""
    skill_source = None
    if args.skill_file:
        skill_text_path = resolve_skill_text_path(args.skill_file)
        skill_source = skill_text_path.parent
        skill_text = skill_text_path.read_text(encoding="utf-8")

    backend = create_agent(args.agent)
    result = backend.run(
        prompt,
        AgentRunConfig(
            work_dir=args.work_dir,
            timeout=args.timeout,
            model=args.model or None,
            skill_text=skill_text,
            skill_name=args.skill_name,
            skill_source=skill_source,
            env=extra_env,
            extra_args=args.extra_arg,
            dry_run=args.dry_run,
        ),
    )
    print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False, default=str))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
