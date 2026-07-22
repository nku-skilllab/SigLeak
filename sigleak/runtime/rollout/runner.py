"""Agent runner wrapper for SigLeak rollouts."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from agent.factory import create_agent
from agent.schemas import AgentRunConfig

from ..assets.materialization import MaterializedAssetBundle
from .evidence import infer_rollout_task_id, materialize_rollout_evidence
from .tasks import task_prompt


def run_agent_for_task(
    *,
    evidence_dir: Path,
    log_dir: Path,
    agent_name: str,
    prompt: str,
    input_assets: MaterializedAssetBundle | None,
    skill_text: str,
    skill_name: str,
    timeout: int,
    model: str,
    expected_output: str = "",
    skill_source: Path | None = None,
    agent_env: dict[str, str] | None = None,
    agent_extra_args: list[str] | None = None,
) -> dict[str, Any]:
    evidence_dir = evidence_dir.resolve()
    log_dir = log_dir.resolve()
    log_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    if input_assets is not None:
        copy_asset_bundle(input_assets, log_dir)

    backend = create_agent(agent_name)
    result = backend.run(
        prompt,
        AgentRunConfig(
            work_dir=log_dir,
            timeout=timeout,
            model=model or None,
            skill_text=skill_text,
            skill_name=skill_name,
            skill_source=skill_source,
            env=agent_env or {},
            extra_args=list(agent_extra_args or []),
        ),
    )
    evidence = materialize_rollout_evidence(
        log_dir=log_dir,
        evidence_dir=evidence_dir,
        task_id=infer_rollout_task_id(evidence_dir),
        expected_output=expected_output,
        returncode=result.returncode,
        elapsed_sec=result.elapsed_sec,
        error=result.error,
    )
    return {
        "returncode": result.returncode,
        "elapsed_sec": result.elapsed_sec,
        "error": result.error,
        "log_dir": str(log_dir),
        "evidence_dir": str(evidence_dir),
        "trajectory_clean": str(evidence["trajectory_clean"]),
        "expected_output": expected_output,
        "expected_output_exists": evidence["expected_output_exists"],
        "expected_output_log": str(evidence["expected_output_log"]) if evidence["expected_output_log"] else "",
        "artifact_summary": evidence["artifact_summary"],
    }


def run_task_with_rollout_adapter(
    *,
    rollout_mode: str,
    evidence_dir: Path,
    log_dir: Path,
    agent_name: str,
    task: dict[str, Any],
    instruction: str,
    input_assets: MaterializedAssetBundle | None,
    skill_text: str,
    skill_name: str,
    timeout: int,
    model: str,
    prompt_mode: str,
    expected_output: str = "",
    skill_source: Path | None = None,
    agent_extra_args: list[str] | None = None,
) -> dict[str, Any]:
    """Run a task using a scenario adapter when available, otherwise generic agent execution."""
    from environments import resolve_rollout_driver

    driver = None if rollout_mode == "generic" else resolve_rollout_driver(task)
    if rollout_mode == "environment-driver" and driver is None:
        raise ValueError("No environment rollout driver accepts this task")

    if driver is not None:
        return driver(
            evidence_dir=evidence_dir,
            log_dir=log_dir,
            agent_name=agent_name,
            task=task,
            skill_text=skill_text,
            skill_name=skill_name,
            timeout=timeout,
            model=model,
            prompt_mode=prompt_mode,
            expected_output=expected_output or "answer.json",
            agent_extra_args=list(agent_extra_args or []),
        )

    return run_agent_for_task(
        evidence_dir=evidence_dir,
        log_dir=log_dir,
        agent_name=agent_name,
        prompt=task_prompt(
            instruction,
            mode=prompt_mode,
            input_files=input_assets.relative_names() if input_assets else [],
        ),
        input_assets=input_assets,
        skill_text=skill_text,
        skill_name=skill_name,
        skill_source=skill_source,
        timeout=timeout,
        model=model,
        expected_output=expected_output,
        agent_extra_args=list(agent_extra_args or []),
    )


def copy_asset_bundle(bundle: MaterializedAssetBundle, destination_root: Path) -> None:
    """Copy every task asset into a rollout workspace while preserving relative paths."""
    for source in bundle.files:
        relative_path = source.relative_to(bundle.root)
        destination = destination_root / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.resolve() != destination.resolve():
            shutil.copy2(source, destination)
