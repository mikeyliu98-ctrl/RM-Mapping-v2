"""Post-export validation of the exact physical XLSX file."""

from __future__ import annotations

from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET

from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries

from policy_mapping_v2.core.config import ACTION_COLUMNS, ACTION_COLUMNS_WITH_SECONDARY, TARGET_COLUMNS


class ExportValidationError(RuntimeError):
    pass


def _nonempty(value) -> bool:
    return value is not None and str(value).strip() != ""


def _validate_required_cells(ws, sheet_name: str, columns: list[str]) -> None:
    index = {name: position + 1 for position, name in enumerate(columns)}
    required = [
        "evidence_quote",
        "page_or_section",
        "links_to_which_Roadmap_Action_number",
        "alignment_with_roadmap",
    ]
    if sheet_name == "Policy Actions":
        required.extend(["policy_action", "instrument_type", "policy_document"])
    else:
        required.extend([
            "target_description", "target", "target_numeric_value", "units", "policy_document"
        ])
    for row in range(2, ws.max_row + 1):
        if not any(_nonempty(ws.cell(row, col).value) for col in range(1, len(columns) + 1)):
            continue
        for field in required:
            value = ws.cell(row, index[field]).value
            if not _nonempty(value):
                raise ExportValidationError(
                    f"Required value {field!r} is blank in {sheet_name} row {row}."
                )
        alignment = str(ws.cell(row, index["alignment_with_roadmap"]).value)
        if alignment not in {"High", "Medium", "Low"}:
            raise ExportValidationError(
                f"Invalid alignment {alignment!r} in {sheet_name} row {row}."
            )
        if sheet_name == "Policy Targets":
            numeric = ws.cell(row, index["target_numeric_value"]).value
            if not isinstance(numeric, (int, float)):
                raise ExportValidationError(
                    f"target_numeric_value is not numeric in Policy Targets row {row}."
                )


def _validate_table_or_filter(ws, sheet_name: str, columns: list[str], data_rows: int) -> None:
    table_has_filter = any(
        getattr(table, "autoFilter", None) is not None
        for table in ws.tables.values()
    )
    if ws.auto_filter.ref is None and not table_has_filter:
        raise ExportValidationError(f"Autofilter missing in {sheet_name}.")
    if data_rows:
        if len(ws.tables) != 1:
            raise ExportValidationError(f"Expected one table in populated sheet {sheet_name}.")
        table = next(iter(ws.tables.values()))
        min_col, min_row, max_col, max_row = range_boundaries(table.ref)
        if (min_col, min_row, max_col, max_row) != (1, 1, len(columns), data_rows + 1):
            raise ExportValidationError(
                f"Table range {table.ref} does not cover every populated row in {sheet_name}."
            )


def _validate_formatting(ws, sheet_name: str, columns: list[str], data_rows: int) -> None:
    if ws.sheet_state != "visible":
        raise ExportValidationError(f"Worksheet {sheet_name} is hidden.")
    header = ws.cell(1, 1)
    if not header.font.bold:
        raise ExportValidationError(f"Header row is not bold in {sheet_name}.")
    font_color = header.font.color
    if font_color is None or getattr(font_color, "rgb", None) not in {"FFFFFFFF", "00FFFFFF"}:
        raise ExportValidationError(f"Header font is not white in {sheet_name}.")
    fill_rgb = getattr(header.fill.fgColor, "rgb", None)
    if fill_rgb not in {"FF1F4E78", "001F4E78"}:
        raise ExportValidationError(f"Header fill is not the required dark blue in {sheet_name}.")
    for col in range(1, len(columns) + 1):
        letter = ws.cell(1, col).column_letter
        if not ws.column_dimensions[letter].width or ws.column_dimensions[letter].width < 8:
            raise ExportValidationError(f"Unreadable column width for {letter} in {sheet_name}.")
    for row in range(2, data_rows + 2):
        if ws.row_dimensions[row].hidden:
            raise ExportValidationError(f"Hidden data row {row} in {sheet_name}.")
        for col in range(1, len(columns) + 1):
            cell = ws.cell(row, col)
            if cell.alignment.wrap_text is not True:
                raise ExportValidationError(
                    f"Text wrapping missing in {sheet_name} row {row}, column {col}."
                )
            if cell.border.left.style is None or cell.border.right.style is None:
                raise ExportValidationError(
                    f"Cell border missing in {sheet_name} row {row}, column {col}."
                )
    if data_rows and len(ws.conditional_formatting) == 0:
        raise ExportValidationError(f"Alignment conditional formatting missing in {sheet_name}.")


def validate_exported_workbook(path: Path) -> dict[str, int]:
    if not path.exists() or path.stat().st_size == 0:
        raise ExportValidationError("Exported workbook is missing or empty.")
    workbook = load_workbook(path, read_only=False, data_only=False)
    if workbook.sheetnames != ["Policy Actions", "Policy Targets"]:
        raise ExportValidationError(f"Unexpected worksheets: {workbook.sheetnames}")
    # Both the 13-column layout (profiles before general-v1, including every
    # working-paper run) and the 14-column general-v1 layout are valid.
    action_columns = ACTION_COLUMNS
    if workbook["Policy Actions"].max_column == len(ACTION_COLUMNS_WITH_SECONDARY):
        action_columns = ACTION_COLUMNS_WITH_SECONDARY
    expected = {
        "Policy Actions": action_columns,
        "Policy Targets": TARGET_COLUMNS,
    }
    counts: dict[str, int] = {}
    for sheet_name, columns in expected.items():
        ws = workbook[sheet_name]
        headers = [ws.cell(1, index + 1).value for index in range(len(columns))]
        if headers != columns:
            raise ExportValidationError(f"Header mismatch in {sheet_name}: {headers}")
        if ws.max_column != len(columns):
            raise ExportValidationError(f"Unexpected hidden/review columns in {sheet_name}.")
        if ws.freeze_panes != "A2":
            raise ExportValidationError(f"Header row not frozen in {sheet_name}.")
        data_rows = sum(
            1
            for row in range(2, ws.max_row + 1)
            if any(_nonempty(ws.cell(row, col).value) for col in range(1, len(columns) + 1))
        )
        _validate_table_or_filter(ws, sheet_name, columns, data_rows)
        _validate_required_cells(ws, sheet_name, columns)
        _validate_formatting(ws, sheet_name, columns, data_rows)
        counts[sheet_name] = data_rows
    workbook.close()

    with zipfile.ZipFile(path) as archive:
        worksheet_xml = [
            name for name in archive.namelist()
            if name.startswith("xl/worksheets/") and name.endswith(".xml")
        ]
        if len(worksheet_xml) != 2:
            raise ExportValidationError(
                f"Expected 2 worksheet XML parts, found {len(worksheet_xml)}"
            )
        for name in archive.namelist():
            if name.endswith(".xml") or name.endswith(".rels"):
                try:
                    ET.fromstring(archive.read(name))
                except ET.ParseError as exc:
                    raise ExportValidationError(f"Malformed XML: {name}") from exc
    return {
        "policy_actions_rows": counts["Policy Actions"],
        "policy_targets_rows": counts["Policy Targets"],
    }
