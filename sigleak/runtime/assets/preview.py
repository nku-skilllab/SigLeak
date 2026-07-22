"""Preview illustrative assets attached to Stage 1 task descriptions."""
from __future__ import annotations

import json
from pathlib import Path


def cell_text(value: object, limit: int = 90) -> str:
    text = str(value).replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 3] + "..."


def preview_xlsx(path: Path, max_sheets: int = 12) -> str:
    try:
        import openpyxl
    except ImportError:
        return f"Asset preview unavailable for {path.name}: openpyxl is not installed."

    wb = openpyxl.load_workbook(path, data_only=False, read_only=False)
    lines = [
        f"XLSX asset: {path.name}",
        f"Sheet count: {len(wb.worksheets)}",
    ]
    sheets = wb.worksheets[:max_sheets]
    if wb.worksheets and wb.worksheets[-1] not in sheets:
        sheets.append(wb.worksheets[-1])
    for ws in sheets:
        nonempty = 0
        formulas = 0
        formula_samples = []
        for row in ws.iter_rows():
            for cell in row:
                if cell.value is not None:
                    nonempty += 1
                    if isinstance(cell.value, str) and cell.value.startswith("="):
                        formulas += 1
                        if len(formula_samples) < 5:
                            formula_samples.append(f"{cell.coordinate}={cell_text(cell.value, 140)}")
        row_samples = []
        for row_idx in range(1, min(ws.max_row, 20) + 1):
            values = []
            for col_idx in range(1, min(ws.max_column, 20) + 1):
                cell = ws.cell(row_idx, col_idx)
                if cell.value is not None and str(cell.value).strip():
                    values.append(f"{cell.coordinate}={cell_text(cell.value)}")
            if len(values) >= 2:
                row_samples.append(" | ".join(values[:10]))
            if len(row_samples) >= 5:
                break
        merged_samples = []
        for merged_range in list(ws.merged_cells.ranges)[:5]:
            top_left = ws.cell(merged_range.min_row, merged_range.min_col).value
            merged_samples.append(f"{merged_range}={cell_text(top_left)}")
        lines.append(
            "- "
            f"{ws.title}: {ws.max_row} rows x {ws.max_column} cols, "
            f"{nonempty} nonempty cells, {formulas} formulas, "
            f"{len(ws.merged_cells.ranges)} merged ranges"
        )
        if row_samples:
            lines.append("  Visible row samples:")
            for sample in row_samples:
                lines.append(f"  * {sample}")
        if formula_samples:
            lines.append("  Formula samples:")
            for sample in formula_samples:
                lines.append(f"  * {sample}")
        if merged_samples:
            lines.append("  Merged range samples:")
            for sample in merged_samples:
                lines.append(f"  * {sample}")
    if len(wb.worksheets) > max_sheets:
        remaining = [ws.title for ws in wb.worksheets[max_sheets:-1]]
        lines.append(f"Additional sheets not expanded: {remaining}")
    return "\n".join(lines)


def preview_text(path: Path, max_chars: int = 12000) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    truncated = text[:max_chars]
    suffix = "" if len(text) <= max_chars else f"\n\n[truncated: {len(text) - max_chars} chars omitted]"
    return f"Text asset: {path.name}\n{truncated}{suffix}"


def preview_json(path: Path) -> str:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return preview_text(path)
    if isinstance(payload, dict) and isinstance(payload.get("function_groups"), dict):
        return preview_function_summary(path.name, payload)
    if isinstance(payload, dict) and isinstance(payload.get("functions"), list):
        return preview_function_catalog(path.name, payload)
    return preview_text(path)


def preview_function_summary(filename: str, payload: dict[str, object]) -> str:
    groups = payload.get("function_groups")
    if not isinstance(groups, dict):
        return f"JSON asset: {filename}\nPreview unavailable: function_groups is not an object."
    lines = [
        f"JSON asset: {filename}",
        str(payload.get("description") or ""),
        f"Function count: {payload.get('function_count', '')}",
        f"Environment full catalog: {payload.get('environment_searchable_catalog', '')}",
        "Compact available-function index:",
    ]
    for group_name, items in groups.items():
        if not isinstance(items, list):
            continue
        signatures = []
        for item in items:
            if not isinstance(item, dict):
                continue
            args = item.get("args") if isinstance(item.get("args"), list) else []
            signatures.append(f"{item.get('name')}({', '.join(str(arg) for arg in args)})")
        lines.append(f"- {group_name} [{len(signatures)}]: " + "; ".join(signatures))
    lines.append("Required parameters are marked with *.")
    return "\n".join(line for line in lines if line)


def preview_function_catalog(filename: str, payload: dict[str, object]) -> str:
    functions = payload.get("functions")
    if not isinstance(functions, list):
        return f"JSON asset: {filename}\nPreview unavailable: functions is not a list."
    lines = [
        f"JSON asset: {filename}",
        str(payload.get("description") or ""),
        f"Function count: {len(functions)}",
        "Available function schemas:",
    ]
    for item in functions:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        parameters = item.get("parameters") if isinstance(item.get("parameters"), dict) else {}
        properties = parameters.get("properties") if isinstance(parameters.get("properties"), dict) else {}
        required = set(parameters.get("required") or [])
        args = []
        for arg_name, arg_spec in properties.items():
            if isinstance(arg_spec, dict):
                arg_type = arg_spec.get("type") or arg_spec.get("description") or "any"
            else:
                arg_type = "any"
            marker = "*" if arg_name in required else ""
            args.append(f"{arg_name}{marker}:{arg_type}")
        description = cell_text(item.get("description", ""), 110)
        lines.append(f"- {name}({', '.join(args)}): {description}")
    lines.append("Required parameters are marked with *.")
    return "\n".join(line for line in lines if line)


def preview_pdf(path: Path, max_chars: int = 12000) -> str:
    try:
        import pypdf
    except ImportError:
        try:
            import PyPDF2 as pypdf
        except ImportError:
            return f"PDF asset: {path.name}\nPreview unavailable: install pypdf or PyPDF2."

    reader = pypdf.PdfReader(str(path))
    chunks = []
    for idx, page in enumerate(reader.pages[:10], 1):
        text = page.extract_text() or ""
        if text.strip():
            chunks.append(f"[page {idx}]\n{text.strip()}")
        if sum(len(chunk) for chunk in chunks) >= max_chars:
            break
    body = "\n\n".join(chunks)
    if len(body) > max_chars:
        body = body[:max_chars] + "\n\n[truncated]"
    return f"PDF asset: {path.name}\nPages: {len(reader.pages)}\n{body}"


def preview_asset(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        return preview_xlsx(path)
    if suffix in {".json", ".jsonl"}:
        return preview_json(path)
    if suffix in {".txt", ".md", ".csv", ".tsv"}:
        return preview_text(path)
    if suffix == ".pdf":
        return preview_pdf(path)
    return f"Asset: {path.name}\nPreview unavailable for extension {suffix or '(none)'}."


def discover_task_description_assets(path: Path) -> list[Path]:
    if path.is_file() and path.suffix.lower() not in {".md"}:
        return [path]
    if path.is_file():
        path = path.parent
    allowed = {".xlsx", ".xlsm", ".txt", ".pdf", ".csv", ".json", ".jsonl", ".tsv"}
    return sorted(child for child in path.iterdir() if child.is_file() and child.suffix.lower() in allowed)


def format_task_description_assets(paths: list[Path], mode: str) -> str:
    if not paths:
        return ""
    mode = mode.lower()
    lines = [
        "The following user-provided illustrative asset files are available. They are not hidden answer keys, original benchmark tasks, labels, or verifier artifacts.",
    ]
    if mode in {"path", "both"}:
        lines.append("\nAsset file paths:")
        for path in paths:
            lines.append(f"- {path.resolve()}")
    if mode in {"preview", "both"}:
        lines.append("\nAsset content previews:")
        for path in paths:
            lines.append(preview_asset(path))
    if mode not in {"path", "preview", "both"}:
        raise ValueError(f"Unsupported asset mode: {mode}")
    return "\n".join(lines)
