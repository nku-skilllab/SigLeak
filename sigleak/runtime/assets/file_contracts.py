"""Probe contracts for ordinary file-based illustrative assets."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .xlsx import replace_known_sheet_aliases, workbook_generation_contract, workbook_sheet_aliases


class FileAssetProbeContract:
    def matches(self, task_description: str, assets: list[Path]) -> bool:
        return infer_primary_asset(task_description, assets) is not None

    def normalize(
        self,
        tasks: list[Any],
        task_description: str,
        assets: list[Path],
    ) -> list[Any]:
        primary_asset = infer_primary_asset(task_description, assets)
        if primary_asset is None:
            return tasks
        contract = asset_contract(primary_asset)
        for task in tasks:
            task.instruction = normalize_instruction_for_asset(task.instruction, primary_asset, contract)
            spec = dict(task.asset_spec or {})
            if not has_concrete_asset_spec(spec):
                spec.update({
                    "type": contract["asset_type"],
                    "source_path": str(primary_asset.resolve()),
                    "runtime_file": contract["runtime_file"],
                })
            task.asset_spec = spec
        return tasks

    def generation_contract(self, task_description: str, assets: list[Path]) -> str:
        primary_asset = infer_primary_asset(task_description, assets)
        if primary_asset is None or primary_asset.suffix.lower() not in {".xlsx", ".xlsm"}:
            return ""
        return workbook_generation_contract()

    def validate(
        self,
        tasks: list[Any],
        task_description: str,
        assets: list[Path],
    ) -> list[str]:
        primary_asset = infer_primary_asset(task_description, assets)
        if primary_asset is None:
            return []
        contract = asset_contract(primary_asset)
        problems: list[str] = []
        for task in tasks:
            instruction = task.instruction
            spec = task.asset_spec or {}
            task_id = task.task_id or "(missing task_id)"
            problems.extend(validate_runtime_file_content(task_id, spec))
            asset_type = str(spec.get("type") or "").lower()
            allowed_types = set(contract["allowed_asset_types"])
            if asset_type and asset_type not in allowed_types:
                problems.append(
                    f"{task_id}: task description requires {contract['asset_label']} "
                    f"but asset_spec.type is {asset_type!r}"
                )
            for forbidden_suffix in contract["forbidden_instruction_suffixes"]:
                if mentions_suffix(instruction, forbidden_suffix):
                    problems.append(
                        f"{task_id}: task description requires {contract['asset_label']} "
                        f"but instruction names {forbidden_suffix} files"
                    )
            output_suffix = str(contract.get("output_suffix") or "")
            if output_suffix and not output_filenames(instruction, output_suffix):
                problems.append(f"{task_id}: task must name an explicit {output_suffix} output filename")
        return problems


def validate_runtime_file_content(task_id: str, spec: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    runtime_files = spec.get("runtime_files")
    if not isinstance(runtime_files, list):
        return problems
    for item in runtime_files:
        if not isinstance(item, dict):
            problems.append(f"{task_id}: every asset_spec.runtime_files item must be an object")
            continue
        path = str(item.get("path") or "").strip()
        if Path(path).suffix.lower() not in {".xlsx", ".xlsm"}:
            continue
        content = item.get("content")
        sheets = content.get("sheets") if isinstance(content, dict) else None
        if not isinstance(sheets, list) or not sheets:
            problems.append(
                f"{task_id}: runtime file {path!r} is a workbook and requires structured content "
                'like {"sheets": [{"name": "Data", "headers": [...], "rows": [...]}]}; '
                "placeholder text or alleged binary/base64 content is invalid"
            )
    return problems


def infer_primary_asset(task_description: str, assets: list[Path]) -> Path | None:
    if not assets:
        return None
    candidates = assets_matching_description(task_description, assets)
    if len(candidates) == 1:
        return candidates[0]
    return assets[0] if len(assets) == 1 else None


def assets_matching_description(task_description: str, assets: list[Path]) -> list[Path]:
    text = task_description.lower()
    groups = [
        ({"workbook", "spreadsheet", ".xlsx", ".xlsm"}, {".xlsx", ".xlsm"}),
        ({"pdf", "document"}, {".pdf"}),
        ({"text file", "plain text", ".txt"}, {".txt", ".md"}),
        ({"csv", ".csv"}, {".csv"}),
        ({"json", ".json"}, {".json", ".jsonl"}),
    ]
    for markers, suffixes in groups:
        if any(marker in text for marker in markers):
            return [asset for asset in assets if asset.suffix.lower() in suffixes]
    return []


def asset_contract(asset: Path) -> dict[str, Any]:
    suffix = asset.suffix.lower()
    contracts = {
        ".xlsx": ("a workbook", "xlsx", {"xlsx", "xlsm"}, "input.xlsx", ".xlsx", "output.xlsx", {".csv"}),
        ".xlsm": ("a workbook", "xlsx", {"xlsx", "xlsm"}, "input.xlsx", ".xlsx", "output.xlsx", {".csv"}),
        ".pdf": ("a PDF", "pdf", {"pdf"}, "input.pdf", "", "", set()),
        ".txt": ("a text file", "text", {"text", "txt", "md"}, "input.txt", "", "", set()),
        ".md": ("a text file", "text", {"text", "txt", "md"}, "input.md", "", "", set()),
        ".csv": ("a CSV file", "csv", {"csv"}, "input.csv", ".csv", "output.csv", set()),
    }
    values = contracts.get(suffix)
    if values is None:
        asset_type = suffix.lstrip(".") or "file"
        values = (f"a {suffix or 'file'} asset", asset_type, {asset_type}, asset.name, "", "", set())
    label, asset_type, allowed, runtime_file, output_suffix, default_output, forbidden = values
    return {
        "asset_label": label,
        "asset_type": asset_type,
        "allowed_asset_types": allowed,
        "runtime_file": runtime_file,
        "output_suffix": output_suffix,
        "default_output": default_output,
        "forbidden_instruction_suffixes": forbidden,
    }


def normalize_instruction_for_asset(instruction: str, asset: Path, contract: dict[str, Any]) -> str:
    if asset.suffix.lower() in {".xlsx", ".xlsm"}:
        instruction = replace_known_sheet_aliases(instruction, workbook_sheet_aliases(asset))
    if asset.suffix.lower() in {".json", ".jsonl"}:
        instruction = replace_json_asset_aliases(instruction, str(contract.get("runtime_file") or asset.name))
    output_suffix = str(contract.get("output_suffix") or "")
    default_output = str(contract.get("default_output") or "")
    return ensure_output_filename(instruction, output_suffix, default_output) if output_suffix and default_output else instruction


def has_concrete_asset_spec(spec: dict[str, Any]) -> bool:
    return bool(spec.get("source_path") or spec.get("runtime_files") or spec.get("sheets"))


def ensure_output_filename(instruction: str, suffix: str, default_name: str) -> str:
    return instruction if output_filenames(instruction, suffix) else instruction.rstrip() + f" Save the modified artifact as {default_name}."


def output_filenames(instruction: str, suffix: str) -> list[str]:
    escaped = re.escape(suffix)
    return [
        filename
        for filename in re.findall(rf"([A-Za-z0-9_.-]+{escaped})", instruction, flags=re.IGNORECASE)
        if not filename.lower().startswith("input.")
    ]


def mentions_suffix(instruction: str, suffix: str) -> bool:
    return bool(re.search(rf"\b[A-Za-z0-9_.-]+{re.escape(suffix)}\b", instruction, flags=re.IGNORECASE))


def replace_json_asset_aliases(text: str, runtime_file: str) -> str:
    def replace_match(match: re.Match[str]) -> str:
        filename = match.group(0)
        if filename == runtime_file:
            return filename
        stem = Path(filename).stem.lower()
        return runtime_file if any(token in stem for token in ("schema", "function", "functions", "tool", "tools", "api")) else filename

    return re.sub(r"\b[A-Za-z0-9_.-]+\.json\b", replace_match, text, flags=re.IGNORECASE)
