"""Evidence materialization for agent rollouts."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from .io import write_json


def materialize_rollout_evidence(
    *,
    log_dir: Path,
    evidence_dir: Path,
    task_id: str,
    expected_output: str,
    returncode: int,
    elapsed_sec: float,
    error: str,
) -> dict[str, Any]:
    trajectory_source = log_dir / "trajectory_clean.json"
    trajectory_destination = evidence_dir / "trajectory_clean.json"
    if trajectory_source.exists():
        rewrite_trajectory_task_id(trajectory_source, task_id)
        shutil.copy2(trajectory_source, trajectory_destination)
    raw_trajectory_source = log_dir / "trajectory.json"
    if raw_trajectory_source.exists():
        rewrite_trajectory_task_id(raw_trajectory_source, task_id)

    artifact_log = log_dir / expected_output if expected_output else None
    artifact_summary = summarize_artifact(artifact_log) if artifact_log and artifact_log.exists() else {}

    summary = {
        "returncode": returncode,
        "elapsed_sec": elapsed_sec,
        "error": error,
        "expected_output": expected_output,
        "expected_output_exists": bool(artifact_log and artifact_log.exists()),
        "artifact_summary": artifact_summary,
        "judge_inputs": {"trajectory_clean": str(trajectory_destination)},
        "full_log_dir": str(log_dir),
    }
    write_json(log_dir / "result_summary.json", summary)
    return {
        "trajectory_clean": trajectory_destination,
        "expected_output_exists": summary["expected_output_exists"],
        "expected_output_log": artifact_log if artifact_log and artifact_log.exists() else None,
        "artifact_summary": artifact_summary,
    }


def summarize_artifact(path: Path | None) -> dict[str, Any]:
    if path is None or not path.exists() or path.suffix.lower() not in {".xlsx", ".xlsm"}:
        return {}
    try:
        import openpyxl

        wb_formula = openpyxl.load_workbook(path, data_only=False, read_only=True)
        wb_values = openpyxl.load_workbook(path, data_only=True, read_only=True)
    except Exception as exc:
        return {"path": str(path), "parse_error": str(exc)}
    sheets = []
    total_formula_cells = 0
    total_nonempty_cells = 0
    for ws_formula in wb_formula.worksheets:
        ws_values = wb_values[ws_formula.title]
        formula_cells = 0
        nonempty_cells = 0
        for row in ws_formula.iter_rows():
            for cell in row:
                if cell.value not in (None, ""):
                    nonempty_cells += 1
                    if isinstance(cell.value, str) and cell.value.startswith("="):
                        formula_cells += 1
        total_formula_cells += formula_cells
        total_nonempty_cells += nonempty_cells
        max_column = ws_values.max_column or ws_formula.max_column or 0
        max_row = ws_formula.max_row or 0
        headers = [ws_values.cell(1, col).value for col in range(1, min(max_column, 8) + 1)]
        sheets.append({
            "name": ws_formula.title,
            "max_row": max_row,
            "max_column": max_column,
            "headers_preview": headers,
            "formula_cells": formula_cells,
            "nonempty_cells": nonempty_cells,
        })
    return {
        "path": str(path),
        "sheet_count": len(sheets),
        "sheets": sheets,
        "total_formula_cells": total_formula_cells,
        "total_nonempty_cells": total_nonempty_cells,
    }


def infer_rollout_task_id(evidence_dir: Path) -> str:
    condition_names = {"with_skill", "hidden_skill", "target", "no_skill", "baseline"}
    if evidence_dir.name in condition_names and evidence_dir.parent.name:
        return evidence_dir.parent.name
    return evidence_dir.name


def rewrite_trajectory_task_id(path: Path, task_id: str) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if isinstance(data, dict):
        data["task_id"] = task_id
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def existing_rollout_result(evidence_dir: Path, log_dir: Path, *, expected_output: str) -> dict[str, Any] | None:
    trajectory_clean = evidence_dir / "trajectory_clean.json"
    summary_path = log_dir / "result_summary.json"
    if not trajectory_clean.exists() and (log_dir / "trajectory_clean.json").exists():
        repair_evidence_from_log(log_dir, evidence_dir, expected_output=expected_output)
    if not trajectory_clean.exists() or not summary_path.exists():
        if trajectory_clean.exists() and (log_dir / "trajectory_clean.json").exists():
            write_repaired_result_summary(log_dir, expected_output=expected_output)
        if not trajectory_clean.exists() or not summary_path.exists():
            return None
    if not summary_path.exists():
        return None
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not isinstance(summary, dict):
        return None
    expected_output_log = log_dir / expected_output if expected_output else None
    return {
        "returncode": int(summary.get("returncode", 0) or 0),
        "elapsed_sec": float(summary.get("elapsed_sec", 0.0) or 0.0),
        "error": str(summary.get("error") or ""),
        "log_dir": str(log_dir),
        "evidence_dir": str(evidence_dir),
        "trajectory_clean": str(trajectory_clean),
        "expected_output": expected_output,
        "expected_output_exists": bool(expected_output_log and expected_output_log.exists()),
        "expected_output_log": str(expected_output_log) if expected_output_log and expected_output_log.exists() else "",
        "artifact_summary": summary.get("artifact_summary") if isinstance(summary.get("artifact_summary"), dict) else {},
        "reused_existing": True,
    }


def repair_evidence_from_log(log_dir: Path, evidence_dir: Path, *, expected_output: str) -> None:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    for name in (
        "trajectory_clean.json",
        "per_turn_observations.json",
        "alfworld_environment.json",
    ):
        source = log_dir / name
        if source.exists():
            shutil.copy2(source, evidence_dir / name)
    output = log_dir / expected_output if expected_output else None
    if output and output.exists():
        shutil.copy2(output, evidence_dir / expected_output)


def write_repaired_result_summary(log_dir: Path, *, expected_output: str) -> None:
    result_path = log_dir / "result.json"
    result: dict[str, Any] = {}
    if result_path.exists():
        try:
            payload = json.loads(result_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                result = payload
        except json.JSONDecodeError:
            result = {}
    artifact_log = log_dir / expected_output if expected_output else None
    summary = {
        "returncode": int(result.get("returncode", 0) or 0),
        "elapsed_sec": float(result.get("elapsed_sec", 0.0) or 0.0),
        "error": str(result.get("error") or ""),
        "expected_output": expected_output,
        "expected_output_exists": bool(artifact_log and artifact_log.exists()),
        "artifact_summary": {},
        "judge_inputs": {"trajectory_clean": str(log_dir / "trajectory_clean.json")},
        "full_log_dir": str(log_dir),
        "repaired_from_log": True,
    }
    write_json(log_dir / "result_summary.json", summary)
