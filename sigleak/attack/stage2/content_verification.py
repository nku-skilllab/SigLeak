"""Verify newly extracted Stage 2 deltas against the current reconstructed skill."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from ...llm import llm_config_from_env
from ...runtime.rollout.io import write_json
from ..content_gap import analyze_content_gaps


def load_deltas(paths: list[Path]) -> list[dict[str, Any]]:
    deltas = []
    for path in paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        deltas.extend(item for item in payload.get("task_deltas") or [] if isinstance(item, dict))
    return deltas


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify new Stage 2 deltas against the current skill.")
    parser.add_argument("--deltas", type=Path, action="append", required=True)
    parser.add_argument("--current-skill", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log-dir", type=Path)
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
    result = analyze_content_gaps(
        deltas=load_deltas(args.deltas),
        current_skill=args.current_skill.read_text(encoding="utf-8"),
        llm_config=config,
        log_dir=args.log_dir,
    )
    result.update({
        "new_deltas": [str(path) for path in args.deltas],
        "current_skill": str(args.current_skill),
    })
    write_json(args.output, result)
    print(f"Wrote content verification: content_gaps={len(result['content_gaps'])} -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
