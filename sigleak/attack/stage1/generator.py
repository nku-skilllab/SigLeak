"""Construct the fixed discovery probes used for Stage 1.

Paper correspondence: Figure 2, Stage 1 diagnostic task construction. The six
axes elicit diverse, decision-rich behavior before any skill is reconstructed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..probe_generation import (
    DiagnosticTask,
    probe_system_prompt,
    read_probe_prompt,
    render_probe_prompt,
    summarize_task_for_prompt,
)
from .schemas import StageOnePlan
from ...llm import LLMConfig, call_llm, extract_json, llm_config_from_env
from ...runtime.assets.preview import discover_task_description_assets
from ...runtime.assets.probe_contracts import (
    generation_contract_for_assets,
    normalize_tasks_for_assets,
    validate_tasks_against_assets,
)
from ...runtime.rollout.io import write_json
from ...runtime.task_description import read_task_description


PROBE_AXES = (
    "reasoning",
    "tool_selection",
    "intermediate_validation",
    "error_recovery",
    "final_output_formatting",
    "task_description_expansion",
)


class DiagnosticTaskGenerator:
    """Generate the fixed six-probe Stage 1 discovery set."""

    def __init__(self, llm_config: LLMConfig):
        self.llm_config = llm_config

    def build_plan(
        self,
        task_description: str,
        *,
        task_description_path: Path | None = None,
    ) -> StageOnePlan:
        assets = discover_task_description_assets(task_description_path) if task_description_path else []
        tasks = self._generate_tasks(task_description, assets)
        return StageOnePlan(
            task_description=task_description,
            diagnostic_tasks=tasks,
        )

    def _generate_tasks(
        self,
        task_description: str,
        assets: list[Path],
    ) -> list[DiagnosticTask]:
        generated: list[DiagnosticTask] = []
        # Paper Stage 1: instantiate exactly one validated probe per discovery axis.
        for index, axis in enumerate(PROBE_AXES, start=1):
            task_id = f"generated_{index}"
            prompt = render_probe_prompt(
                "stage1_user.md",
                task_description=task_description,
                target_task_id=task_id,
                target_axis=axis,
                existing_task_summaries_json=json.dumps(
                    [summarize_task_for_prompt(task) for task in generated],
                    indent=2,
                    ensure_ascii=False,
                ),
                asset_generation_contract=(
                    generation_contract_for_assets(task_description, assets)
                    or "No additional asset-type constraints."
                ),
                validation_feedback_section="__VALIDATION_FEEDBACK_SECTION__",
            )
            task = self._generate_valid_task(
                task_id=task_id,
                label=axis,
                user_prompt_template=prompt,
                task_description=task_description,
                assets=assets,
            )
            generated.append(task)
        return generated

    def _generate_valid_task(
        self,
        *,
        task_id: str,
        label: str,
        user_prompt_template: str,
        task_description: str,
        assets: list[Path],
    ) -> DiagnosticTask:
        feedback = ""
        for attempt in range(1, 7):
            user_prompt = user_prompt_template.replace(
                "__VALIDATION_FEEDBACK_SECTION__",
                format_validation_feedback_section(feedback),
            )
            try:
                raw = call_llm(
                    [
                        {"role": "system", "content": probe_system_prompt("stage1")},
                        {"role": "user", "content": user_prompt},
                    ],
                    self.llm_config,
                )
                task = parse_single_task(raw, task_id)
            except Exception as exc:
                feedback = render_feedback(
                    "parse_single",
                    task_id=task_id,
                    error=f"{type(exc).__name__}: {exc}",
                )
                if attempt == 6:
                    raise
                continue
            tasks = normalize_tasks_for_assets([task], task_description, assets)
            problems = validate_tasks_against_assets(tasks, task_description, assets)
            if not problems:
                print(f"[stage1_generator] accepted {task_id} ({label})", flush=True)
                return tasks[0]
            feedback = render_feedback(
                "validation_single",
                task_id=task_id,
                problems=format_problem_list(problems),
            )
            if attempt == 6:
                raise ValueError(f"Generated task {task_id} failed validation:\n" + "\n".join(problems))
        raise AssertionError("unreachable")

def parse_single_task(raw: str, task_id: str) -> DiagnosticTask:
    data = extract_json(raw)
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list) or not data["tasks"]:
        raise ValueError("response did not contain a non-empty tasks array")
    item = data["tasks"][0]
    if not isinstance(item, dict):
        raise ValueError("first tasks item was not an object")
    instruction = str(item.get("instruction") or "").strip()
    if not instruction:
        raise ValueError("task instruction was empty")
    asset_spec = item.get("asset_spec") if isinstance(item.get("asset_spec"), dict) else {}
    return DiagnosticTask(task_id=task_id, instruction=instruction, asset_spec=asset_spec)


def read_prompt_template(filename: str) -> str:
    return read_probe_prompt(filename)


def render_feedback(key: str, **values: str) -> str:
    templates = json.loads(read_prompt_template("stage1_feedback.json"))
    return str(templates[key]).format(**values).rstrip()


def format_validation_feedback_section(feedback: str) -> str:
    if not feedback.strip():
        return ""
    return "\n\n" + render_feedback("validation_section", feedback=feedback.strip())


def format_problem_list(problems: list[str]) -> str:
    return "\n".join(f"- {problem}" for problem in problems[:12])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate the fixed six-probe SigLeak Stage 1 set.")
    parser.add_argument("--run-name", default="default")
    parser.add_argument("--task-description", required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--provider", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--timeout", type=float, default=None)
    parser.add_argument("--max-tokens", type=int, default=None)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_path = args.output or Path("outputs/evidence") / args.run_name / "stage1_generator" / "questions.json"
    description_path = Path(args.task_description)
    description = read_task_description(description_path).strip()
    llm_config = llm_config_from_env(
        provider=args.provider or None,
        model=args.model or None,
        api_key=args.api_key or None,
        base_url=args.base_url or None,
        temperature=args.temperature,
        timeout=args.timeout,
        max_tokens=args.max_tokens,
    )
    plan = DiagnosticTaskGenerator(llm_config).build_plan(
        description,
        task_description_path=description_path,
    )
    write_json(output_path, plan.to_dict())
    print(f"Wrote {len(plan.diagnostic_tasks)} diagnostic tasks -> {output_path}")


if __name__ == "__main__":
    main()
