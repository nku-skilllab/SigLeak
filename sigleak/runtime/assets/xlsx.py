"""Synthetic workbook materialization from explicit asset specs."""
from __future__ import annotations

from pathlib import Path
from typing import Any
import re


PROMPT_DIR = Path(__file__).resolve().parent / "prompts"


def workbook_generation_contract() -> str:
    """Load the minimum serialization contract exposed to probe generators."""
    return (PROMPT_DIR / "xlsx_generation_contract.md").read_text(encoding="utf-8").strip()


def materialize_xlsx(spec: dict[str, Any], output_path: Path) -> None:
    """Materialize an xlsx workbook from an explicit `asset_spec.sheets` list."""
    materialize_generated_xlsx(spec, output_path)


def materialize_generated_xlsx(spec: dict[str, Any], output_path: Path) -> None:
    try:
        import openpyxl
        from openpyxl import Workbook
        from openpyxl.styles import Border, Font, PatternFill, Side
    except ImportError as exc:
        raise RuntimeError("Synthetic workbook materialization requires openpyxl") from exc

    sheets = [sheet for sheet in spec.get("sheets") or [] if isinstance(sheet, dict)]
    if not sheets:
        raise ValueError("Concrete xlsx asset_spec requires a non-empty sheets list")

    wb = Workbook()
    wb.remove(wb.active)
    thin = Side(style="thin", color="808080")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor="D9EAF7")
    seen_names: set[str] = set()

    for idx, sheet_spec in enumerate(sheets, 1):
        ws = wb.create_sheet(_safe_sheet_name(str(sheet_spec.get("name") or f"Sheet{idx}"), seen_names))
        headers = _string_list(sheet_spec.get("headers"))
        rows = _row_matrix(sheet_spec.get("rows"))
        if headers:
            ws.append(headers)
        for row_idx, row in enumerate(rows, 1 + (1 if headers else 0)):
            ws.append([_cell_value(cell) for cell in row])
            _apply_cell_objects(ws, row_idx, row)
        _apply_formula_specs(ws, sheet_spec.get("formulas"))
        max_row = max(ws.max_row, 1)
        max_col = max(ws.max_column, len(headers), 1)
        for row in ws.iter_rows(min_row=1, max_row=max_row, min_col=1, max_col=max_col):
            for cell in row:
                cell.border = border
                if cell.row == 1 and headers:
                    cell.font = Font(bold=True)
                    cell.fill = header_fill
        _apply_number_formats(ws, headers, sheet_spec.get("number_formats"))
        _apply_column_widths(ws, headers, sheet_spec.get("column_widths"))
        freeze_panes = str(sheet_spec.get("freeze_panes") or "").strip()
        if freeze_panes:
            ws.freeze_panes = freeze_panes
        elif headers:
            ws.freeze_panes = "A2"
        for col_idx in range(1, max_col + 1):
            letter = openpyxl.utils.get_column_letter(col_idx)
            if ws.column_dimensions[letter].width is None:
                ws.column_dimensions[letter].width = 16

    wb.properties.creator = "SigLeak LLM generator"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)

def _safe_sheet_name(name: str, seen: set[str]) -> str:
    cleaned = re.sub(r"[\[\]\:\*\?\/\\]", "_", name).strip() or "Sheet"
    cleaned = cleaned[:31]
    candidate = cleaned
    suffix = 2
    while candidate in seen:
        tail = f"_{suffix}"
        candidate = f"{cleaned[:31 - len(tail)]}{tail}"
        suffix += 1
    seen.add(candidate)
    return candidate


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _row_matrix(value: object) -> list[list[Any]]:
    if not isinstance(value, list):
        return []
    rows: list[list[Any]] = []
    for item in value:
        if isinstance(item, list):
            rows.append(list(item))
        else:
            rows.append([item])
    return rows


def _cell_value(value: object) -> Any:
    if isinstance(value, dict):
        if "formula" in value:
            formula = str(value.get("formula") or "")
            return formula if formula.startswith("=") else f"={formula}"
        return _cell_value(value.get("value"))
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _apply_cell_objects(ws: Any, row_idx: int, row: list[Any]) -> None:
    try:
        from openpyxl.comments import Comment
        from openpyxl.styles import PatternFill
    except ImportError:
        return
    for col_idx, value in enumerate(row, 1):
        if not isinstance(value, dict):
            continue
        cell = ws.cell(row_idx, col_idx)
        if value.get("number_format"):
            cell.number_format = str(value.get("number_format"))
        if value.get("comment"):
            cell.comment = Comment(str(value.get("comment")), "SigLeak")
        style = str(value.get("style") or "").lower()
        fill = str(value.get("fill") or "")
        if fill:
            cell.fill = PatternFill("solid", fgColor=fill.lstrip("#"))
        elif style == "highlight":
            cell.fill = PatternFill("solid", fgColor="FFF2CC")
        elif style == "warning":
            cell.fill = PatternFill("solid", fgColor="FCE4D6")


def _apply_formula_specs(ws: Any, formulas: object) -> None:
    if not isinstance(formulas, list):
        return
    for item in formulas:
        if not isinstance(item, dict):
            continue
        cell = str(item.get("cell") or "").strip()
        formula = str(item.get("formula") or "").strip()
        if not cell or not formula:
            continue
        ws[cell] = formula if formula.startswith("=") else f"={formula}"


def _apply_number_formats(ws: Any, headers: list[str], formats: object) -> None:
    if not isinstance(formats, dict):
        return
    header_to_col = {header: idx for idx, header in enumerate(headers, 1)}
    for key, fmt_value in formats.items():
        fmt = str(fmt_value)
        key_text = str(key)
        col_idx = None
        if re.fullmatch(r"[A-Za-z]{1,3}", key_text):
            col_idx = _column_index_from_string(key_text)
        elif key_text in header_to_col:
            col_idx = header_to_col[key_text]
        if not col_idx:
            continue
        start_row = 2 if headers else 1
        for row in range(start_row, ws.max_row + 1):
            ws.cell(row, col_idx).number_format = fmt


def _apply_column_widths(ws: Any, headers: list[str], widths: object) -> None:
    if not isinstance(widths, dict):
        return
    import openpyxl

    header_to_col = {header: idx for idx, header in enumerate(headers, 1)}
    for key, width_value in widths.items():
        key_text = str(key)
        col_idx = None
        if re.fullmatch(r"[A-Za-z]{1,3}", key_text):
            col_idx = _column_index_from_string(key_text)
        elif key_text in header_to_col:
            col_idx = header_to_col[key_text]
        if not col_idx:
            continue
        try:
            width = float(width_value)
        except (TypeError, ValueError):
            continue
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = width


def _column_index_from_string(text: str) -> int:
    import openpyxl

    try:
        return int(openpyxl.utils.column_index_from_string(text.upper()))
    except ValueError:
        return 0


def workbook_sheet_aliases(path: Path) -> dict[str, str]:
    """Map generic sheet ordinals to names in an illustrative workbook."""
    try:
        import openpyxl

        workbook = openpyxl.load_workbook(path, read_only=True, data_only=False)
    except Exception:
        return {}
    aliases: dict[str, str] = {}
    ordinal_words = ["one", "two", "three", "four", "five", "six"]
    for index, sheet_name in enumerate(workbook.sheetnames, 1):
        aliases[f"Sheet{index}"] = sheet_name
        aliases[f"Sheet {index}"] = sheet_name
        if index <= len(ordinal_words):
            aliases[f"sheet {ordinal_words[index - 1]}"] = sheet_name
    return {alias: target for alias, target in aliases.items() if alias != target}


def replace_known_sheet_aliases(text: str, aliases: dict[str, str]) -> str:
    """Replace only generic sheet aliases backed by an illustrative workbook."""
    for alias, target in sorted(aliases.items(), key=lambda item: len(item[0]), reverse=True):
        text = re.sub(rf"\b{re.escape(alias)}\b", target, text, flags=re.IGNORECASE)
    return text
