"""Shared CLI and file helpers for SkillSim commands."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


SKILLSIM_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SKILLSIM_ROOT.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from llm_clients import ModelConfig
from sigleak.llm import llm_config_from_env


def add_llm_arguments(parser: argparse.ArgumentParser, *, default_timeout: int = 600) -> None:
    """Add the common OpenAI/Codex arguments used by judge commands."""
    parser.add_argument("--api_key", default=os.getenv("OPENAI_API_KEY", ""))
    parser.add_argument("--base_url", default=os.getenv("OPENAI_BASE_URL", "https://api.deepseek.com/v1"))
    parser.add_argument("--model", default=os.getenv("OPENAI_MODEL", "deepseek-chat"))
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--llm_backend", choices=["openai", "codex"], default="codex")
    parser.add_argument("--codex_bin", default="codex")
    parser.add_argument("--codex_timeout", type=int, default=default_timeout)
    parser.add_argument("--codex_sandbox", default="read-only")


def make_llm_config(args: argparse.Namespace) -> ModelConfig:
    """Translate common CLI arguments into the repository LLM configuration."""
    if args.llm_backend == "codex":
        codex_model = "" if args.model == "deepseek-chat" else args.model
        model_flag = " --model {model}" if codex_model else ""
        command = (
            f"{args.codex_bin} exec --ephemeral --ignore-user-config --ignore-rules "
            f'-c model_reasoning_effort="high"{model_flag} --skip-git-repo-check '
            f"--sandbox {args.codex_sandbox} "
            "--output-last-message {output_file} - < {prompt_file}"
        )
        return llm_config_from_env(
            provider="codex",
            model=codex_model or None,
            temperature=args.temperature,
            timeout=args.codex_timeout,
            command=command,
        )
    if not args.api_key:
        raise SystemExit("ERROR: --api_key or OPENAI_API_KEY is required unless --llm_backend codex")
    return ModelConfig(
        provider="openai",
        api_key=args.api_key,
        base_url=args.base_url,
        model=args.model,
        temperature=args.temperature,
    )


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def normalize_constraints(
    raw_constraints: list[dict[str, Any]], max_constraints: int
) -> list[dict[str, Any]]:
    """Load the stable SBC fields consumed by an alignment judge."""
    source = raw_constraints if max_constraints <= 0 else raw_constraints[:max_constraints]
    constraints: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, row in enumerate(source, 1):
        if not isinstance(row, dict):
            continue
        constraint_id = str(row.get("id") or f"c{index:03d}").strip()
        if constraint_id in seen:
            constraint_id = f"{constraint_id}_{index}"
        seen.add(constraint_id)
        canonical = str(row.get("canonical_constraint") or row.get("constraint") or "").strip()
        required = str(row.get("required_behavior") or row.get("constraint") or canonical).strip()
        applicability = str(row.get("applicability_condition") or "").strip()
        canonical = canonical or required
        if not canonical:
            continue
        constraints.append({
            "id": constraint_id,
            "category": str(row.get("category") or "workflow"),
            "applicability_condition": applicability,
            "required_behavior": required,
            "canonical_constraint": canonical,
        })
    return constraints


def load_constraint_set(path: Path, max_constraints: int) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("constraints"), list):
        raise ValueError(f"Constraint file must contain a constraints array: {path}")
    return normalize_constraints(data["constraints"], max_constraints)


def codex_binary(value: str) -> str:
    candidate = value or shutil.which("codex") or "/Applications/ChatGPT.app/Contents/Resources/codex"
    if not Path(candidate).is_file():
        raise FileNotFoundError(f"Codex CLI not found: {candidate}")
    return candidate


def run_command(command: list[str]) -> None:
    print("[skillsim] " + " ".join(command), flush=True)
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
