"""Create the exact two-sheet v2.6 workbook with no audit worksheet."""

from __future__ import annotations

from io import BytesIO
import math
import re

import xlsxwriter

from policy_mapping_v2.core.config import ACTION_COLUMNS, ACTION_COLUMNS_WITH_SECONDARY, TARGET_COLUMNS
from policy_mapping_v2.core.schemas import PolicyMappingResult

ACTION_WIDTHS = [14, 28, 44, 18, 62, 11, 48, 28, 34, 26, 72, 18, 72]
ACTION_WIDTHS_WITH_SECONDARY = [*ACTION_WIDTHS[:4], 18, *ACTION_WIDTHS[4:]]
TARGET_WIDTHS = [14, 28, 44, 18, 18, 48, 30, 16, 18, 16, 20, 24, 38, 11, 48, 28, 34, 72, 18, 72]


def safe_country_name(country: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "-", country.strip())
    return re.sub(r"\s+", "_", cleaned) or "Country"


def _display(value):
    if hasattr(value, "value"):
        return value.value
    return "" if value is None else value


def _write_sheet(workbook, name, columns, widths, records, alignment_index):
    ws = workbook.add_worksheet(name)
    ws.freeze_panes(1, 0)
    ws.set_row(0, 38)
    header = workbook.add_format({
        "bold": True, "font_color": "#FFFFFF", "bg_color": "#1F4E78",
        "align": "center", "valign": "vcenter", "text_wrap": True,
        "border": 1, "border_color": "#A6A6A6",
    })
    body_blue = workbook.add_format({"bg_color": "#DDEBF7", "valign": "top", "text_wrap": True, "border": 1, "border_color": "#B4C6E7"})
    body_white = workbook.add_format({"bg_color": "#FFFFFF", "valign": "top", "text_wrap": True, "border": 1, "border_color": "#B4C6E7"})
    center_blue = workbook.add_format({"bg_color": "#DDEBF7", "align": "center", "valign": "top", "text_wrap": True, "border": 1, "border_color": "#B4C6E7"})
    center_white = workbook.add_format({"bg_color": "#FFFFFF", "align": "center", "valign": "top", "text_wrap": True, "border": 1, "border_color": "#B4C6E7"})
    high = workbook.add_format({"bg_color": "#C6EFCE", "font_color": "#006100", "align": "center", "border": 1})
    medium = workbook.add_format({"bg_color": "#FFEB9C", "font_color": "#9C6500", "align": "center", "border": 1})
    low = workbook.add_format({"bg_color": "#D9E1F2", "font_color": "#404040", "align": "center", "border": 1})
    centered = {"year", "instrument_type", "alignment_with_roadmap", "by_when", "baseline_year", "target_numeric_value"}
    for col, (field, width) in enumerate(zip(columns, widths)):
        ws.write(0, col, field, header)
        ws.set_column(col, col, width)
    for row_index, record in enumerate(records, start=1):
        longest_wrapped = max(
            len(str(_display(record.get(field))))
            for field in columns
            if field in {"policy_action", "target_description", "evidence_quote", "explanation"}
        )
        row_height = min(360, max(60, 18 * math.ceil(longest_wrapped / 110)))
        ws.set_row(row_index, row_height)
        blue = row_index % 2 == 1
        for col, field in enumerate(columns):
            value = _display(record.get(field))
            fmt = (center_blue if blue else center_white) if field in centered else (body_blue if blue else body_white)
            if isinstance(value, (int, float)) and field in {"target_numeric_value", "baseline_value"}:
                ws.write_number(row_index, col, value, fmt)
            else:
                ws.write(row_index, col, value, fmt)
    last_row = max(1, len(records))
    if records:
        table_name = "PolicyActionsTable" if name == "Policy Actions" else "PolicyTargetsTable"
        ws.add_table(0, 0, len(records), len(columns) - 1, {
            "name": table_name,
            "style": "Table Style Medium 2",
            "columns": [{"header": field, "header_format": header} for field in columns],
            "autofilter": True,
        })
    else:
        ws.autofilter(0, 0, 0, len(columns) - 1)
    for value, fmt in (("High", high), ("Medium", medium), ("Low", low)):
        ws.conditional_format(1, alignment_index, last_row, alignment_index, {
            "type": "text", "criteria": "containing", "value": value, "format": fmt,
        })


def uses_action_secondary_layout(actions, rules_version: str = "") -> bool:
    """general-v1 and later export the second linkage column on Policy Actions."""
    return "general-v1" in (rules_version or "") or any(
        "second_Roadmap_Action_linkage" in type(row).model_fields for row in actions
    )


def build_policy_mapping_workbook(result: PolicyMappingResult) -> bytes:
    return build_policy_mapping_rows_workbook(
        result.policy_actions, result.policy_targets,
        action_secondary=uses_action_secondary_layout(
            result.policy_actions, getattr(result.audit_report, "rules_version", "")),
    )


def build_policy_mapping_rows_workbook(actions, targets, *, action_secondary=None) -> bytes:
    if action_secondary is None:
        action_secondary = uses_action_secondary_layout(actions)
    columns = ACTION_COLUMNS_WITH_SECONDARY if action_secondary else ACTION_COLUMNS
    widths = ACTION_WIDTHS_WITH_SECONDARY if action_secondary else ACTION_WIDTHS
    output = BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    _write_sheet(
        workbook, "Policy Actions", columns, widths,
        [row.model_dump(mode="json") for row in actions], columns.index("alignment_with_roadmap"),
    )
    _write_sheet(
        workbook, "Policy Targets", TARGET_COLUMNS, TARGET_WIDTHS,
        [row.model_dump(mode="json") for row in targets], TARGET_COLUMNS.index("alignment_with_roadmap"),
    )
    workbook.close()
    output.seek(0)
    return output.getvalue()
