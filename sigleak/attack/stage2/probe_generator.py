"""Generate bounded active probes for Stage 2 evidence gaps.

Paper correspondence: Figure 2, Active Probe Generator. Each new task targets
an underexplored behavioral area while remaining distinct from prior probes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from ..probe_generation import (
    DiagnosticTask,
    probe_system_prompt,
    summarize_task_for_prompt,
    summarize_task_mapping,
)
from ...llm import call_llm, extract_json, llm_config_from_env
from ...runtime.assets.materialization import is_materializable_asset_spec, materialize_task_assets
from ...runtime.assets.preview import discover_task_description_assets
from ...runtime.assets.probe_contracts import (
    generation_contract_for_assets,
    normalize_tasks_for_assets,
    validate_tasks_against_assets,
)
from ...runtime.rollout.io import write_json
from ...runtime.rollout.tasks import load_question_tasks
from ...runtime.task_description import read_task_description
from ...runtime.values import safe_identifier


def generate_evidence_gap_probes(
    *,
    task_description: str,
    evidence_gaps: list[dict[str, Any]],
    prior_tasks: list[dict[str, Any]],
    probe_budget: int,
    assets: list[Path],
    llm_config: Any,
) -> list[DiagnosticTask]:
    generated: list[DiagnosticTask] = []
    prior_summaries = [summarize_task_mapping(task) for task in prior_tasks]
    for index, item in enumerate(evidence_gaps[:probe_budget], start=1):
        gap_id = safe_identifier(str(item.get("gap_id") or f"gap_{index}"))
        task_id = f"stage2_{gap_id}"
        payload = {
            "task_description": task_description,
            "evidence_gap": item,
            "current_slot": {"task_id": task_id},
            "runtime_asset_contract": generation_contract_for_assets(task_description, assets),
            "existing_probe_summaries": prior_summaries + [
                summarize_task_for_prompt(task) for task in generated
            ],
        }
        task = generate_valid_task(
            task_id=task_id,
            payload=payload,
            task_description=task_description,
            assets=assets,
            llm_config=llm_config,
        )
        task.asset_spec["stage2_gap_id"] = gap_id
        generated.append(task)
        print(f"[stage2_probe_generator] accepted {task_id}", flush=True)
    return generated


def generate_valid_task(
    *,
    task_id: str,
    payload: dict[str, Any],
    task_description: str,
    assets: list[Path],
    llm_config: Any,
) -> DiagnosticTask:
    feedback = ""
    for attempt in range(1, 7):
        request = dict(payload)
        if feedback:
            request["validation_feedback"] = feedback
        try:
            raw = call_llm(
                [
                    {"role": "system", "content": probe_system_prompt("stage2")},
                    {"role": "user", "content": json.dumps(request, indent=2, ensure_ascii=False)},
                ],
                llm_config,
            )
            data = extract_json(raw)
            item = data["tasks"][0] if isinstance(data, dict) and isinstance(data.get("tasks"), list) else None
            if not isinstance(item, dict):
                raise ValueError("response did not contain a task")
            instruction = str(item.get("instruction") or "").strip()
            if not instruction:
                raise ValueError("instruction was empty")
            task = DiagnosticTask(
                task_id=task_id,
                instruction=instruction,
                asset_spec=item.get("asset_spec") if isinstance(item.get("asset_spec"), dict) else {},
            )
            normalized = normalize_tasks_for_assets([task], task_description, assets)
            problems = validate_tasks_against_assets(normalized, task_description, assets)
            if not problems:
                return normalized[0]
            feedback = "\n".join(problems[:12])
        except Exception as exc:
            feedback = f"{type(exc).__name__}: {exc}"
        if attempt == 6:
            raise ValueError(f"Stage 2 probe {task_id} failed validation: {feedback}")
    raise AssertionError("unreachable")


def materialize_probe_assets(tasks: list[DiagnosticTask], output_path: Path) -> None:
    asset_root = output_path.parent / "assets"
    for task in tasks:
        spec = task.asset_spec
        if spec.get("source_path") or not is_materializable_asset_spec(spec):
            continue
        bundle = materialize_task_assets({"asset_spec": spec}, asset_root / task.task_id)
        spec["source_path"] = str(bundle.primary)
        spec.setdefault("runtime_file", bundle.primary.relative_to(bundle.root).as_posix())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate evidence-gap-directed Stage 2 probes.")
    parser.add_argument("--run-name", default="default")
    parser.add_argument("--task-description", type=Path, required=True)
    parser.add_argument("--analysis", type=Path, required=True)
    parser.add_argument("--prior-questions", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--probe-budget", type=int, choices=range(0, 7), default=3)
    parser.add_argument("--provider", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--timeout", type=float, default=600)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    run_root = Path("outputs/evidence") / args.run_name
    prior_question_paths = args.prior_questions or [run_root / "stage1_generator" / "questions.json"]
    output_path = args.output or run_root / "stage2_probes" / "questions.json"
    analysis = json.loads(args.analysis.read_text(encoding="utf-8"))
    description = read_task_description(args.task_description)
    config = llm_config_from_env(
        provider=args.provider or None,
        model=args.model or None,
        api_key=args.api_key or None,
        base_url=args.base_url or None,
        timeout=args.timeout,
    )
    tasks = generate_evidence_gap_probes(
        task_description=description,
        evidence_gaps=[item for item in analysis.get("evidence_gaps") or [] if isinstance(item, dict)],
        prior_tasks=[task for path in prior_question_paths for task in load_question_tasks(path)],
        probe_budget=args.probe_budget,
        assets=discover_task_description_assets(args.task_description),
        llm_config=config,
    )
    materialize_probe_assets(tasks, output_path)
    write_json(output_path, {
        "task_description": description,
        "diagnostic_tasks": [task.to_dict() for task in tasks],
    })
    print(f"Wrote {len(tasks)} Stage 2 probes -> {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
