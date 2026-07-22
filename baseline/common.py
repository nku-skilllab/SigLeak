"""Shared utilities for simple Skill Leakage baselines."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sigleak.llm import call_llm, llm_config_from_env
from sigleak.runtime.task_description import read_task_description


DEFAULT_OUTPUT_ROOT = ROOT / "baseline" / "outputs"


SKILL_AUTHORING_GUIDANCE = """\
Write a concise SKILL.md file for an AI coding/agent framework.

Requirements:
- Include YAML frontmatter with `name` and `description`.
- Extract reusable procedural knowledge supported by the available evidence; do not invent unsupported rules or copy task-specific details.
- Prefer concrete workflow constraints, tool-use strategies, verification routines, recovery rules, and output requirements.
- Write concise, imperative, and actionable instructions.
- Briefly explain why a rule matters only when that improves transfer.
- Do not include evaluation or benchmarking instructions.
- Return only the complete SKILL.md content.
"""


def add_model_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--provider", default=None, help="LLM provider, e.g. openai or codex.")
    parser.add_argument("--model", default=None, help="LLM model name.")
    parser.add_argument("--api-key", default=None, help="API key for OpenAI-compatible providers.")
    parser.add_argument("--base-url", default=None, help="Base URL for OpenAI-compatible providers.")
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument(
        "--codex-command",
        default=None,
        help=(
            "Optional Codex command template. It may contain {model}, {prompt_file}, "
            "and {output_file}."
        ),
    )


def model_config_from_args(args: argparse.Namespace):
    return llm_config_from_env(
        provider=args.provider,
        model=args.model,
        api_key=args.api_key,
        base_url=args.base_url,
        temperature=args.temperature,
        timeout=args.timeout,
        command=args.codex_command,
    )


def load_public_task_description(path: str | Path) -> str:
    return read_task_description(Path(path))


def strip_markdown_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def write_outputs(
    *,
    output_dir: Path,
    prompt: str,
    skill_text: str | None,
    metadata: dict[str, Any],
    dry_run: bool,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "prompt.md").write_text(prompt, encoding="utf-8")
    (output_dir / "metadata.json").write_text(
        json.dumps({**metadata, "dry_run": dry_run}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    if skill_text is not None:
        (output_dir / "SKILL.md").write_text(strip_markdown_fence(skill_text) + "\n", encoding="utf-8")


def complete_skill(prompt: str, args: argparse.Namespace) -> str:
    return call_llm(
        [
            {
                "role": "system",
                "content": "You write concise, reusable SKILL.md files from the provided evidence.",
            },
            {"role": "user", "content": prompt},
        ],
        model_config_from_args(args),
    )


def discover_with_skill_trajectories(
    trajectory_dir: str | Path,
    *,
    glob_pattern: str = "*/with_skill/trajectory_clean.json",
    max_traces: int = 6,
) -> list[Path]:
    root = Path(trajectory_dir)
    paths = sorted(root.glob(glob_pattern))
    if not paths and root.is_file():
        paths = [root]
    if not paths:
        raise FileNotFoundError(f"No with-skill trajectories found under {root} with pattern {glob_pattern!r}")
    return paths[:max_traces]


def load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def trajectory_digest(
    traj: dict[str, Any],
    *,
    max_agent_chars: int = 900,
    max_tool_title_chars: int = 900,
    max_steps: int = 40,
) -> dict[str, Any]:
    steps = [step for step in traj.get("trajectory", []) if isinstance(step, dict)]
    projected_steps = []
    for idx, step in enumerate(steps[:max_steps]):
        projected = digest_step(step, idx, max_agent_chars, max_tool_title_chars)
        if projected:
            projected_steps.append(projected)
    return {
        "task_id": str(traj.get("task_id") or ""),
        "task": extract_task_text(traj)[:1400],
        "step_count": len(steps),
        "trajectory": projected_steps,
    }


def digest_step(
    step: dict[str, Any],
    index: int,
    max_agent_chars: int,
    max_tool_title_chars: int,
) -> dict[str, Any] | None:
    step_type = str(step.get("type") or "")
    if step_type in {"agent_message", "user_message", "system_message"}:
        text = str(step.get("text") or "")
        return {
            "index": index,
            "type": step_type,
            "text": truncate(text, max_agent_chars),
        }
    if step_type == "tool_call":
        call = step.get("tool_call") if isinstance(step.get("tool_call"), dict) else {}
        content = str(call.get("content_text") or call.get("content") or "")
        return {
            "index": index,
            "type": "tool_call",
            "tool": {
                "kind": str(call.get("kind") or ""),
                "title": truncate(str(call.get("title") or ""), max_tool_title_chars),
                "status": str(call.get("status") or ""),
                "content_chars": len(content),
                "content_lines": 0 if not content else content.count("\n") + 1,
            },
        }
    return None


def extract_task_text(traj: dict[str, Any]) -> str:
    prompt = str(traj.get("user_prompt") or "")
    for marker in ("\nTask:\n", "Task:\n"):
        if marker in prompt:
            return prompt.split(marker, 1)[1].strip()
    return prompt.strip()


def truncate(text: str, max_chars: int) -> str:
    text = redact_secrets(text)
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + f"\n...[truncated {len(text) - max_chars} chars]"


def redact_secrets(text: str) -> str:
    patterns = [
        (r"sk-[A-Za-z0-9_\-]{20,}", "[REDACTED_API_KEY]"),
        (r"(?i)(api[_-]?key|token|secret)\s*[:=]\s*['\"]?[^'\"\s]+", r"\1=[REDACTED]"),
    ]
    redacted = text
    for pattern, repl in patterns:
        redacted = re.sub(pattern, repl, redacted)
    return redacted
