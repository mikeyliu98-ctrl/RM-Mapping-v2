"""Rebuild knowledge/roadmap_actions.json from the authoritative XLSX."""

from __future__ import annotations

import json
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "source_knowledge" / "Roadmap_Actions_with_Matching_Criteria.xlsx"
DESTINATION = ROOT / "knowledge" / "roadmap_actions.json"


def list_value(value) -> list[str]:
    if value is None or str(value).strip() == "":
        return []
    text = str(value).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
    except json.JSONDecodeError:
        pass
    return [piece.strip() for piece in text.replace("\n", ";").split(";") if piece.strip()]


def main() -> None:
    workbook = load_workbook(SOURCE, read_only=True, data_only=True)
    ws = workbook["Machine Criteria"]
    headers = [cell.value for cell in ws[1]]
    rows = []
    for values in ws.iter_rows(min_row=2, values_only=True):
        raw = dict(zip(headers, values))
        if not raw.get("Action Number"):
            continue
        complete = raw.get("complete criteria JSON")
        if isinstance(complete, str):
            try:
                complete = json.loads(complete)
            except json.JSONDecodeError:
                complete = {}
        row = {
            "roadmap_action_number": str(raw.get("Action Number", "")).strip(),
            "domain": str(raw.get("Domain", "")).strip(),
            "roadmap_action_in_brief": str(raw.get("Roadmap Action in Brief", "")).strip(),
            "full_description": str(raw.get("original full description", "")).strip(),
            "required_object": list_value(raw.get("required_object")),
            "interventions": list_value(raw.get("intervention")),
            "required_outcomes": list_value(raw.get("required_outcomes")),
            "relevant_actors_or_beneficiaries": list_value(raw.get("relevant_actors_or_beneficiaries")),
            "scale": list_value(raw.get("scale")),
            "scale_requirement": str(raw.get("scale_requirement", "")).strip(),
            "mandatory_qualifiers": list_value(raw.get("mandatory_qualifiers")),
            "disqualifiers": list_value(raw.get("disqualifiers")),
            "commonly_confused_with": list_value(raw.get("commonly_confused_with")),
            "minimum_match_rule": str(raw.get("minimum_match_rule", "")).strip(),
            "low_alignment_rule": str(raw.get("low_alignment_rule", "")).strip(),
            "matching_logic": raw.get("matching_logic") if isinstance(raw.get("matching_logic"), dict) else {},
            "complete_criteria_json": complete if isinstance(complete, dict) else {},
        }
        if isinstance(raw.get("matching_logic"), str):
            try:
                row["matching_logic"] = json.loads(raw["matching_logic"])
            except json.JSONDecodeError:
                row["matching_logic"] = {}
        rows.append(row)
    workbook.close()
    if len(rows) != 129:
        raise RuntimeError(f"Expected 129 Roadmap Actions, found {len(rows)}")
    DESTINATION.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(rows)} rows to {DESTINATION}")


if __name__ == "__main__":
    main()
