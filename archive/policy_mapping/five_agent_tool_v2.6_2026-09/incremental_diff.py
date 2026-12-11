"""Compare a regenerated result with the latest validated workbook."""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from config import ACTION_COLUMNS, TARGET_COLUMNS
from schemas import PolicyMappingResult


def _normalize(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return str(value).strip()


def _sheet_records(path: Path, sheet_name: str, columns: list[str]) -> list[dict]:
    workbook = load_workbook(path, read_only=True, data_only=False)
    if sheet_name not in workbook.sheetnames:
        workbook.close()
        return []
    ws = workbook[sheet_name]
    headers = [ws.cell(1, index + 1).value for index in range(len(columns))]
    if headers != columns:
        workbook.close()
        raise RuntimeError(f"Previous workbook has incompatible {sheet_name} headers.")
    records = []
    for row in range(2, ws.max_row + 1):
        values = [_normalize(ws.cell(row, col + 1).value) for col in range(len(columns))]
        if any(value != "" for value in values):
            records.append(dict(zip(columns, values)))
    workbook.close()
    return records


def _stable_key(record: dict, kind: str) -> tuple:
    if kind == "action":
        return (
            record.get("policy_document", ""),
            record.get("evidence_quote", ""),
            record.get("page_or_section", ""),
        )
    return (
        record.get("policy_document", ""),
        record.get("evidence_quote", ""),
        record.get("page_or_section", ""),
        record.get("target_description", ""),
    )


def _fingerprint(record: dict, columns: list[str]) -> tuple:
    return tuple(_normalize(record.get(column, "")) for column in columns)


def _diff(old: list[dict], new: list[dict], columns: list[str], kind: str) -> tuple[int, int, int]:
    old_by_key = {_stable_key(record, kind): record for record in old}
    new_by_key = {_stable_key(record, kind): record for record in new}
    old_keys = set(old_by_key)
    new_keys = set(new_by_key)
    added = len(new_keys - old_keys)
    removed = len(old_keys - new_keys)
    modified = sum(
        _fingerprint(old_by_key[key], columns) != _fingerprint(new_by_key[key], columns)
        for key in old_keys & new_keys
    )
    return added, modified, removed


def apply_incremental_counts(
    result: PolicyMappingResult,
    previous_workbook: Path | None,
) -> None:
    if previous_workbook is None or not Path(previous_workbook).is_file():
        result.audit_report.counts.update({
            "actions_added": len(result.policy_actions),
            "actions_modified": 0,
            "actions_removed": 0,
            "targets_added": len(result.policy_targets),
            "targets_modified": 0,
            "targets_removed": 0,
        })
        return
    old_actions = _sheet_records(Path(previous_workbook), "Policy Actions", ACTION_COLUMNS)
    old_targets = _sheet_records(Path(previous_workbook), "Policy Targets", TARGET_COLUMNS)
    new_actions = [row.model_dump(mode="json") for row in result.policy_actions]
    new_targets = [row.model_dump(mode="json") for row in result.policy_targets]
    action_counts = _diff(old_actions, new_actions, ACTION_COLUMNS, "action")
    target_counts = _diff(old_targets, new_targets, TARGET_COLUMNS, "target")
    result.audit_report.counts.update({
        "actions_added": action_counts[0],
        "actions_modified": action_counts[1],
        "actions_removed": action_counts[2],
        "targets_added": target_counts[0],
        "targets_modified": target_counts[1],
        "targets_removed": target_counts[2],
    })
