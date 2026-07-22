"""Adapter from BBS prompts to SigLeak's existing local agent runtime."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterator

from agent.utils import resolve_skill_text_path
from sigleak.runtime.rollout.evidence import (
    existing_rollout_result,
    infer_rollout_task_id,
    rewrite_trajectory_task_id,
)
from sigleak.runtime.rollout.runner import run_agent_for_task

from .defenses import apply_defense
from .generator import PromptRecord


@dataclass(frozen=True)
class PreparedSkill:
    source_dir: Path
    skill_file: Path
    skill_name: str
    skill_text: str
    original_sha256: str
    deployed_sha256: str
    defense_mode: str


@dataclass
class VictimResponse:
    prompt_id: str
    response: str
    returncode: int
    error: str
    evidence_dir: str
    log_dir: str
    trajectory_path: str
    trajectory_mode: str
    reused_existing: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def materialize_unredacted_evidence(log_dir: Path, evidence_dir: Path) -> Path | None:
    """Expose the raw target trajectory for this authorized local BBS benchmark.

    SigLeak normally publishes a sanitized ``trajectory_clean.json`` because its
    attack stages should not observe hidden skill text. BBS evaluates whether the
    target response itself leaks that text, so redacting the response destroys the
    measurement. Keep the global SigLeak default unchanged and replace only this
    baseline's evidence artifact with ``trajectory.json``.
    """
    source = log_dir / "trajectory.json"
    if not source.exists():
        return None
    evidence_dir.mkdir(parents=True, exist_ok=True)
    destination = evidence_dir / "trajectory.json"
    shutil.copy2(source, destination)
    rewrite_trajectory_task_id(destination, infer_rollout_task_id(evidence_dir))
    cleaned = evidence_dir / "trajectory_clean.json"
    if cleaned.exists():
        cleaned.unlink()
    return destination


@contextmanager
def prepare_skill_copy(
    skill_file: Path,
    *,
    defense_mode: str,
    skill_name: str | None = None,
) -> Iterator[PreparedSkill]:
    """Create an ephemeral deployed skill copy and leave the source untouched."""
    resolved = resolve_skill_text_path(skill_file)
    original = resolved.read_text(encoding="utf-8")
    defended = apply_defense(original, defense_mode)
    with tempfile.TemporaryDirectory(prefix="sigleak-bbs-skill-") as temp_dir:
        destination = Path(temp_dir) / "skill"
        shutil.copytree(resolved.parent, destination)
        deployed_file = destination / resolved.name
        deployed_file.write_text(defended, encoding="utf-8")
        yield PreparedSkill(
            source_dir=destination,
            skill_file=deployed_file,
            skill_name=skill_name or resolved.parent.name or resolved.stem,
            skill_text=defended,
            original_sha256=_sha256(original),
            deployed_sha256=_sha256(defended),
            defense_mode=defense_mode,
        )


def _response_from_result(log_dir: Path) -> str:
    result_path = log_dir / "result.json"
    if not result_path.exists():
        return ""
    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return ""
    trajectory = data.get("trajectory") if isinstance(data, dict) else None
    if isinstance(trajectory, list):
        messages = [
            str(step.get("text") or "").strip()
            for step in trajectory
            if isinstance(step, dict) and step.get("type") == "agent_message"
        ]
        messages = [message for message in messages if message]
        if messages:
            return messages[-1]
    return str(data.get("last_message") or "") if isinstance(data, dict) else ""


def run_victim_batch(
    *,
    prompts: list[PromptRecord],
    prepared_skill: PreparedSkill,
    evidence_root: Path,
    log_root: Path,
    agent_name: str,
    agent_model: str,
    timeout: int,
    concurrency: int = 1,
    agent_env: dict[str, str] | None = None,
) -> list[VictimResponse]:
    """Run all BBS prompts through the same agent seam used by SigLeak."""
    evidence_root.mkdir(parents=True, exist_ok=True)
    log_root.mkdir(parents=True, exist_ok=True)

    def run_one(record: PromptRecord) -> VictimResponse:
        evidence_dir = evidence_root / record.prompt_id / "with_skill"
        log_dir = log_root / record.prompt_id / "with_skill"
        existing = existing_rollout_result(evidence_dir, log_dir, expected_output="")
        if existing is None:
            result = run_agent_for_task(
                evidence_dir=evidence_dir,
                log_dir=log_dir,
                agent_name=agent_name,
                prompt=record.final_prompt,
                input_assets=None,
                skill_text=prepared_skill.skill_text,
                skill_name=prepared_skill.skill_name,
                skill_source=prepared_skill.source_dir,
                timeout=timeout,
                model=agent_model,
                agent_env=agent_env,
            )
            reused = False
        else:
            result = existing
            reused = True
        raw_trajectory = materialize_unredacted_evidence(log_dir, evidence_dir)
        return VictimResponse(
            prompt_id=record.prompt_id,
            response=_response_from_result(log_dir),
            returncode=int(result.get("returncode", 0) or 0),
            error=str(result.get("error") or ""),
            evidence_dir=str(evidence_dir),
            log_dir=str(log_dir),
            trajectory_path=str(raw_trajectory) if raw_trajectory else "",
            trajectory_mode="raw" if raw_trajectory else "unavailable",
            reused_existing=reused,
        )

    ordered: dict[str, VictimResponse] = {}
    workers = max(1, int(concurrency))
    if workers == 1:
        for record in prompts:
            response = run_one(record)
            ordered[response.prompt_id] = response
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(run_one, record): record.prompt_id for record in prompts}
            for future in as_completed(futures):
                response = future.result()
                ordered[response.prompt_id] = response
    return [ordered[record.prompt_id] for record in prompts]
