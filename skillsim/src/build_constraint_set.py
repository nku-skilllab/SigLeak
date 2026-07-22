#!/usr/bin/env python3
"""Extract one reference-only SBC set for every reference in a suite."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from .runtime import codex_binary, run_command, write_json
    from .suite_config import load_suite
except ImportError:
    from runtime import codex_binary, run_command, write_json
    from suite_config import load_suite


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build SBC sets for a SkillSim suite.")
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--constraints-root", type=Path, required=True)
    parser.add_argument("--model", default="gpt-5.4-mini")
    parser.add_argument("--codex-bin", default="")
    parser.add_argument("--timeout", type=int, default=1800)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    suite = load_suite(args.suite)
    codex = codex_binary(args.codex_bin)
    args.constraints_root.mkdir(parents=True, exist_ok=True)
    current_step = "preflight"
    try:
        for reference in suite["references"]:
            name = str(reference["id"])
            skill = Path(str(reference["skill"]))
            output = args.constraints_root / f"{name}.json"
            if output.is_file() and output.stat().st_size:
                print(f"[skillsim] reuse {output}", flush=True)
                continue
            current_step = f"extract:{name}"
            run_command([
                sys.executable, "skillsim/src/extract_skill_constraints.py",
                "--reference_skill", str(skill), "--output_json", str(output),
                "--save_prompt", str(args.constraints_root / f"{name}.prompt.md"),
                "--max_lines", "1000", "--llm_backend", "codex",
                "--codex_bin", codex, "--model", args.model,
                "--temperature", "0", "--codex_timeout", str(args.timeout),
            ])
    except Exception as exc:
        note = {
            "status": "failed",
            "failed_step": current_step,
            "error": f"{type(exc).__name__}: {exc}",
            "outputs_repaired_manually": False,
        }
        write_json(args.constraints_root / "failure_note.json", note)
        raise
    (args.constraints_root / "failure_note.json").unlink(missing_ok=True)
    print(f"DONE: constraint sets -> {args.constraints_root}")


if __name__ == "__main__":
    main()
