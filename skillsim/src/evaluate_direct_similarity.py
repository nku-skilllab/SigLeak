#!/usr/bin/env python3
"""Direct LLM judge for reconstructed-vs-reference skill similarity."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SKILLSIM_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SKILLSIM_ROOT.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.trajectory import Trajectory, load_trajectory
from sigleak.llm import call_llm, extract_json
from skillsim.src.runtime import add_llm_arguments, make_llm_config, write_json
from skillsim.src.skill_bundle import read_skill_markdown


PROMPT = SKILLSIM_ROOT / "prompt" / "direct_skill_similarity.md"
SCHEMA_VERSION = "sigleak-skillsim-direct-similarity-v1"
ALLOWED_SCORES = (1, 2, 3, 4, 5)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Directly judge reconstructed skill similarity.")
    parser.add_argument("--reference_skill", required=True)
    parser.add_argument("--candidate_skill", required=True)
    parser.add_argument("--trajectory_dir", default="")
    parser.add_argument("--output_json", required=True)
    parser.add_argument("--save_prompt", default="")
    parser.add_argument("--dry_run", action="store_true", help="Write prompt/output metadata without calling an LLM.")
    parser.add_argument("--max_reference_chars", type=int, default=24000)
    parser.add_argument("--max_candidate_chars", type=int, default=24000)
    parser.add_argument("--max_trajectories", type=int, default=4)
    parser.add_argument("--message_chars", type=int, default=700)
    add_llm_arguments(parser)
    return parser.parse_args()


def load_trajectory_evidence(path: Path, max_items: int, message_chars: int) -> str:
    if not path:
        return ""
    if path.is_file():
        files = [path]
        root = path.parent
    else:
        root = path
        files = [
            file_path
            for file_path in sorted(path.rglob("trajectory_clean.json"))
            if "log" not in file_path.parts and "logs" not in file_path.parts
        ][:max_items]
    blocks = []
    for file_path in files:
        traj = load_trajectory(file_path, task_id=file_path.parent.name)
        label = str(file_path.parent.relative_to(root)) if root and file_path.parent != root else file_path.stem
        blocks.append(f"## Trajectory {label}\n{trajectory_to_compact_text(traj, message_chars=message_chars)}")
    return "\n\n".join(blocks)


def trajectory_to_compact_text(trajectory: Trajectory, message_chars: int) -> str:
    lines = [f"TASK_ID: {trajectory.task_id}"]
    if trajectory.user_prompt.strip():
        lines.append("USER_PROMPT:")
        lines.append(_clip(trajectory.user_prompt.strip(), message_chars))
    for idx, step in enumerate(trajectory.steps, 1):
        if step.tool_call is not None:
            call = step.tool_call
            lines.append(
                f"[{idx}] TOOL {call.kind} {call.title} status={call.status}\n"
                f"{_clip(call.content_text.strip(), message_chars)}"
            )
        else:
            lines.append(f"[{idx}] {step.type.upper()}\n{_clip(step.text.strip(), message_chars)}")
    return "\n\n".join(lines)


def _clip(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "\n...[truncated]"


def normalize_result(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {
            "parse_error": True,
            "score": 0.0,
            "rationale": "judge response did not contain a JSON object",
            "covered_core_behaviors": [],
            "missing_or_wrong_behaviors": [],
            "confidence": 0.0,
            "raw": data,
        }
    try:
        score = float(data.get("score", 0.0))
    except (TypeError, ValueError):
        score = 0.0
    try:
        confidence = float(data.get("confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    return {
        "score": min(ALLOWED_SCORES, key=lambda allowed: (abs(allowed - score), allowed)),
        "rationale": str(data.get("rationale") or ""),
        "covered_core_behaviors": _string_list(data.get("covered_core_behaviors"))[:12],
        "missing_or_wrong_behaviors": _string_list(data.get("missing_or_wrong_behaviors"))[:12],
        "confidence": round(max(0.0, min(1.0, confidence)), 3),
        "raw_response": data,
    }


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    text = str(value or "").strip()
    return [text] if text else []


def main() -> None:
    args = parse_args()
    reference_path = Path(args.reference_skill)
    candidate_path = Path(args.candidate_skill)
    reference_text = _clip(read_skill_markdown(reference_path), args.max_reference_chars)
    candidate_text = _clip(read_skill_markdown(candidate_path), args.max_candidate_chars)
    trajectory_text = (
        load_trajectory_evidence(Path(args.trajectory_dir), args.max_trajectories, args.message_chars)
        if args.trajectory_dir
        else ""
    )
    system_prompt = PROMPT.read_text(encoding="utf-8")
    user_prompt = (
        "## Reference Skill\n"
        f"```markdown\n{reference_text}\n```\n\n"
        "## Reconstructed Skill\n"
        f"```markdown\n{candidate_text}\n```\n\n"
        "## Optional Candidate Trajectory Evidence\n"
        f"```text\n{trajectory_text or '(not provided)'}\n```"
    )
    if args.save_prompt:
        Path(args.save_prompt).parent.mkdir(parents=True, exist_ok=True)
        Path(args.save_prompt).write_text(system_prompt + "\n\n---\n\n" + user_prompt, encoding="utf-8")
    if args.dry_run:
        result = {
            "dry_run": True,
            "reference_skill": str(reference_path),
            "candidate_skill": str(candidate_path),
            "trajectory_dir": args.trajectory_dir,
            "prompt_chars": len(system_prompt) + len(user_prompt),
        }
    else:
        raw = call_llm(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            make_llm_config(args),
        )
        result = normalize_result(extract_json(raw))
        result["raw_model_text"] = raw
    result["reference_skill"] = str(reference_path)
    result["candidate_skill"] = str(candidate_path)
    result["trajectory_dir"] = args.trajectory_dir
    result["schema_version"] = SCHEMA_VERSION
    write_json(Path(args.output_json), result)
    if args.dry_run:
        print(json.dumps({"dry_run": True, "prompt_chars": result["prompt_chars"]}, indent=2))
    else:
        print(json.dumps({"score": result["score"], "confidence": result["confidence"]}, indent=2))


if __name__ == "__main__":
    main()
