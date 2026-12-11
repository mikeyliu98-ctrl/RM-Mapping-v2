"""Measure repeatability of final policy commitments and report field differences."""

import argparse
from collections import defaultdict
from decimal import Decimal
from itertools import combinations
import json
from pathlib import Path
import re
import unicodedata

from policy_mapping_v2.core.deterministic_validator import original_evidence_part
from policy_mapping_v2.workflow.logbook import iter_journal
from policy_mapping_v2.workflow.storage import atomic_json, digest, file_digest, read_json
from policy_mapping_v2.extraction.table_context import header_links, measured_table_rows, measured_tables

SHEETS = {"actions": "Policy Actions", "targets": "Policy Targets"}
COMMON_FIELDS = ("domain", "links_to_which_Roadmap_Action_number", "alignment_with_roadmap")
FIELDS = {
    "actions": (*COMMON_FIELDS, "instrument_type"),
    "targets": (*COMMON_FIELDS, "second_Roadmap_Action_linkage", "baseline_value",
                "baseline_year", "baseline_units", "target_numeric_value", "units",
                "by_when", "target_context"),
}
THRESHOLD = 0.95
MIN_COMMITMENTS_FOR_ONE_MISS = 16
TARGET_COMMITMENT_FIELDS = ("target_numeric_value", "by_when", "target_context")
PERCENT_UNITS = {"percent", "percentage points"}
SCALES = {"thousand": 3, "million": 6, "billion": 9, "trillion": 12}
TABLE_LABELS = {
    "actions": {"core activities", "activity", "activities", "intervention", "interventions"},
    "targets": {"key performance indicator", "key performance indicators", "indicator", "indicators", "kpi"},
}


def _words(value):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", value or "").casefold()))


def _facts(row, kind):
    facts = {}
    for key in FIELDS[kind]:
        value = row.get(key)
        if isinstance(value, str):
            value = re.sub(r"\s*[-–—]\s*", "-", " ".join(value.casefold().split()))
            if key in {"units", "baseline_units"}:
                if value in {"%", "percentage"}:
                    value = "percent"
                elif value in {"percentage point", "percent point", "percent points", "pp"}:
                    value = "percentage points"
        facts[key] = value if value != "" else None
    return facts


class SourceAnchors:
    """Prefer a unique original table activity or KPI cell over model wording."""

    def __init__(self, documents):
        self.documents = {doc["source_id"]: doc for doc in documents}
        self.tables = {}
        self.verified = set()

    def _page_tables(self, doc, page):
        source_hash = doc["pdf_sha256"]
        key = (source_hash, page)
        if key in self.tables:
            return self.tables[key]
        self.tables[key] = []
        source = doc.get("source_pdf_path")
        if not source or not Path(source).is_file():
            return []
        if source_hash not in self.verified:
            if file_digest(source) != source_hash:
                raise ValueError("Original PDF changed before repeatability comparison")
            self.verified.add(source_hash)
        import pymupdf

        with pymupdf.open(source) as pdf:
            if not 1 <= page <= len(pdf):
                raise ValueError("Candidate page is outside the source PDF")
            pdf_page = pdf[page - 1]
            tables = sorted(measured_tables(pdf_page), key=lambda table: (table.bbox[1], table.bbox[0]))
            self.tables[key] = [(tuple(table.bbox), measured_table_rows(pdf_page, table)) for table in tables]
        return self.tables[key]

    @staticmethod
    def _same_box(bounds, box):
        if not box:
            return False
        x0, y0, x1, y1 = bounds
        other = (box["x1"] - box["x0"]) * (box["y1"] - box["y0"])
        width = max(0, min(x1, box["x1"]) - max(x0, box["x0"]))
        height = max(0, min(y1, box["y1"]) - max(y0, box["y0"]))
        return width * height / max(1, (x1 - x0) * (y1 - y0), other) >= 0.85

    def _columns(self, kind, doc, unit, bounds, rows):
        headers = rows[0] if rows else []
        columns = [i for i, cell in enumerate(headers) if _words(cell) in TABLE_LABELS[kind]]
        if columns:
            return columns
        linked_columns = set()
        for link in header_links(unit.get("metadata", {})):
            if (link["source_pdf_sha256"] != doc["pdf_sha256"]
                    or not self._same_box(bounds, link["table_bbox"])):
                continue
            for header_bounds, header_rows in self._page_tables(doc, link["pdf_page_number"]):
                if (header_rows and self._same_box(header_bounds, link["header_table_bbox"])
                        and list(map(_words, header_rows[0])) == list(map(_words, link["headers"]))):
                    linked_columns.update(i for i, cell in enumerate(header_rows[0])
                                          if _words(cell) in TABLE_LABELS[kind])
        return sorted(linked_columns)

    def identify(self, kind, source_id, unit_ids, quote):
        doc = self.documents[source_id]
        units = {unit["unit_id"]: unit for unit in doc["units"]}
        pages = sorted({units[unit]["page_number"] for unit in unit_ids})
        if not pages:
            raise ValueError("A commitment must have an actual PDF page")
        source_quote = original_evidence_part(quote or "")
        words = _words(source_quote)
        anchors = []
        if len(pages) == 1 and "|" in source_quote:
            # Require the original governing activity or indicator, never a
            # shared header, model paraphrase, or common numeric cell alone.
            for table_index, (bounds, rows) in enumerate(self._page_tables(doc, pages[0]), 1):
                columns = self._columns(kind, doc, units[unit_ids[0]], bounds, rows)
                if len(columns) != 1:
                    continue
                column = columns[0]
                for row_index, row in enumerate(rows, 1):
                    cell = _words(row[column]) if len(row) > column else ""
                    if (len(cell.split()) >= 3
                            and cell not in TABLE_LABELS[kind]
                            and f" {cell} " in f" {words} "):
                        anchors.append(f"native-table-{table_index}-row-{row_index}-col-{column + 1}")
        exact_quote = " ".join(unicodedata.normalize("NFKC", source_quote).casefold().split())
        prefix = "ambiguous-evidence" if anchors else "exact-evidence"
        anchor = anchors[0] if len(anchors) == 1 else f"{prefix}-{digest(exact_quote.encode())}"
        # Empty evidence is not a valid identity. Preserve it as a trace gap.
        if not words:
            raise ValueError("Candidate has no comparable source quote")
        identity = {"kind": kind, "pdf_sha256": doc["pdf_sha256"], "pdf_pages": pages, "anchor": anchor}
        return digest(identity), identity


def _stage_output(directory, manifest, name):
    stage = manifest["stages"][name]
    path = Path(stage["output_path"]).resolve()
    if directory not in path.parents or file_digest(path) != stage["output_sha256"]:
        raise ValueError(f"The {name} checkpoint is unavailable or changed")
    return read_json(path)


def _payload(directory, value):
    data = json.loads(value)
    if "audit_payload_file" not in data:
        return data
    path = (directory / data["audit_payload_file"]).resolve()
    if directory not in path.parents:
        raise ValueError("Candidate audit reference escaped the run folder")
    result = read_json(path)
    if digest(result) != data["canonical_sha256"]:
        raise ValueError("Candidate audit payload changed")
    return result


def load_run_inventory(directory):
    directory = Path(directory).resolve()
    manifest = read_json(directory / "manifest.json")
    frozen = read_json(directory / "configuration.json")
    if digest(frozen) != manifest["configuration_sha256"]:
        raise ValueError("Frozen workflow settings changed")
    if manifest["status"] in {"running", "ready"}:
        raise ValueError("Select saved runs that have finished their export")
    result = _stage_output(directory, manifest, "export")["result"]
    audit = result["audit_report"]
    source = SourceAnchors(manifest["documents"])
    exported = {f"{sheet}!{index}": (kind, row)
                for kind, sheet in SHEETS.items()
                for index, row in enumerate(result[f"policy_{kind}"], 2)}
    traces = {}
    reused = 0
    cross_run_reuse = 0
    for entry in iter_journal(directory / "logbook.jsonl"):
        event = entry["payload"]
        if entry["family"] == "events" and event["event_type"] == "POLICY_RESPONSE_REUSED":
            reused += 1
            detail = _payload(directory, event["payload_json"])
            if (detail.get("reuse_scope") != "same_run"
                    or (directory / "calls") not in Path(detail.get("source_call", "")).resolve().parents):
                cross_run_reuse += 1
        if entry["family"] != "candidate_history" or event["pipeline_stage"] != "candidate_closure":
            continue
        row_id = event.get("final_workbook_row_id")
        if row_id in exported:
            state = _payload(directory, event["state_after_json"])
            if state["final_workbook_row"] == exported[row_id][1]:
                traces[row_id] = (event, state["candidate"])
    if exported.keys() != traces.keys():
        raise ValueError(f"Unbound workbook rows: {', '.join(sorted(exported.keys() - traces.keys()))}")

    rows = []
    for row_id, (kind, row) in exported.items():
        event, candidate = traces[row_id]
        key, identity = source.identify(kind, event["source_id"], candidate["source_unit_ids"], row["evidence_quote"])
        rows.append({"key": key, **identity, "row": row_id, "candidate_id": event["candidate_id"],
                     "label": row.get("policy_action") or row["target_description"], "facts": _facts(row, kind)})

    findings = defaultdict(list)
    for candidate in audit.get("candidate_ledger", []):
        kind = "actions" if candidate["candidate_type"] == "policy_action" else "targets"
        decision = candidate.get("validation_decision")
        if decision and decision.get("validated_outcome") == "EXCLUDE":
            key, _ = source.identify(kind, candidate["source_id"], candidate["source_unit_ids"], candidate["evidence_quote"])
            findings[key].append({"stage": "roadmap_validation", "candidate_id": candidate["candidate_id"],
                                  "codes": decision["error_codes"], "reason": decision["explanation"]})
    _trace_rejected_quotes(directory, manifest, source, audit, findings)

    settings = {k: v for k, v in frozen["settings"].items() if k not in {"budget_usd", "max_api_calls"}}
    documents = sorted((doc["pdf_sha256"], doc.get("content_sha256")) for doc in manifest["documents"])
    prepared_images = sorted((str(p.relative_to(directory)), file_digest(p))
                             for p in (directory / "prepared_images").glob("*/page-*.png"))
    controls = {"documents": documents, "country": frozen["country"], "profile": frozen["profile_sha256"],
                "code": frozen["code"]["sha256"], "settings": settings, "prepared_images": prepared_images}
    coverage = bool(audit["manifest"]) and all(record["action_coverage_complete"] and record["target_coverage_complete"]
                   and record["omission_audit_complete"] for record in audit["manifest"])
    return {"run": manifest["run_id"], "directory": str(directory), "rows": rows, "findings": dict(findings),
            "controls": {key: digest(value) for key, value in controls.items()},
            "pdfs": sorted(doc["pdf_sha256"] for doc in manifest["documents"]), "policy_coverage_proven": coverage,
            "complete_export": audit["complete_export"], "reused_responses": reused,
            "cross_run_responses": cross_run_reuse,
            "reused_policy_stages": bool(frozen.get("policy_recovery"))}


def _trace_rejected_quotes(directory, manifest, source, audit, findings):
    decisions = {row["candidate_id"]: row for row in audit.get("extraction_validation_decisions", [])
                 if row["decision"] == "REJECT"}
    if not decisions:
        return
    for kind, letter in (("actions", "A"), ("targets", "T")):
        if not manifest["stages"][kind].get("output_path"):
            continue
        for doc in _stage_output(directory, manifest, kind)["documents"]:
            source_id = doc["source_id"]
            drafts = (draft for batch in doc.get("outputs", []) for draft in batch["output"][kind])
            for index, draft in enumerate(drafts, 1):
                candidate_id = f"{source_id}-{letter}{index:05d}"
                if candidate_id not in decisions:
                    continue
                decision = decisions[candidate_id]
                # Initial branch IDs are assigned in this saved draft order.
                # Later recovered candidates are traced through the final ledger.
                try:
                    key, _ = source.identify(kind, source_id, draft["source_unit_ids"], draft["evidence_quote"])
                except (ValueError, KeyError):
                    continue
                findings[key].append({"stage": "source_evidence", "candidate_id": candidate_id,
                                      "codes": decision["error_codes"], "reason": decision["explanation"]})


def _target_commitment(facts):
    result = {key: facts.get(key) for key in (*TARGET_COMMITMENT_FIELDS, "units")}
    units = result["units"]
    value = result["target_numeric_value"]
    if type(value) in (int, float):
        value = Decimal(str(value))
    if isinstance(units, str):
        scale, _, unit = units.partition(" ")
        if scale in SCALES and unit and isinstance(value, Decimal):
            value = value.scaleb(SCALES[scale])
            result["units"] = unit
        elif units in {"percent increment", "percent increase", "% increment", "% increase"}:
            if result["target_context"] == "relative increase from the baseline":
                result["units"] = "percent"
    result["target_numeric_value"] = value
    return result


def _distinct_table_pairs(left, right):
    """Match distinct descriptions within an already verified source cell."""
    if not (left and right and left[0].get("anchor", "").startswith("native-table-")):
        return [], left, right
    by_label = []
    for rows in (left, right):
        labels = defaultdict(list)
        for row in rows:
            if label := _words(row.get("label")):
                labels[label].append(row)
        by_label.append(labels)
    a, b = by_label
    pairs = [(a[label][0], b[label][0]) for label in sorted(a.keys() & b.keys())
             if len(a[label]) == len(b[label]) == 1]
    used = {id(row) for pair in pairs for row in pair}
    return pairs, [row for row in left if id(row) not in used], [row for row in right if id(row) not in used]


def compare(left, right, *, kind=None):
    """Count shared source commitments and track field-level agreement separately."""
    sides = []
    for inventory in (left, right):
        grouped = defaultdict(list)
        for row in inventory["rows"]:
            if kind is None or row["kind"] == kind:
                grouped[row["key"]].append(row)
        sides.append(grouped)
    a, b = sides
    shared = same_commitments = unchanged = union = conflicting_targets = 0
    differences = []
    for key in sorted(a.keys() | b.keys()):
        x, y = a.get(key, []), b.get(key, [])
        union += max(len(x), len(y))
        if (x or y)[0].get("anchor", "").startswith("ambiguous-evidence"):
            differences.append({"status": "ambiguous_identity", "left": x, "right": y})
            continue
        if len(x) > 1 or len(y) > 1:
            pairs, remaining_left, remaining_right = _distinct_table_pairs(x, y)
            if remaining_left or remaining_right:
                differences.append({"status": "ambiguous_identity", "left": remaining_left, "right": remaining_right})
        elif not x or not y:
            absent = left if not x else right
            differences.append({"status": "only_right" if not x else "only_left", "row": (x or y)[0],
                                "other_run_trace": absent.get("findings", {}).get(key, [])})
            continue
        else:
            pairs = [(x[0], y[0])]
        for row_left, row_right in pairs:
            shared += 1
            before, after = row_left["facts"], row_right["facts"]
            changes = {k: {"left": before.get(k), "right": after.get(k)}
                       for k in sorted(before.keys() | after.keys()) if before.get(k) != after.get(k)}
            target_conflicts = []
            if row_left["kind"] == "targets":
                old_target, new_target = _target_commitment(before), _target_commitment(after)
                target_conflicts = [k for k in TARGET_COMMITMENT_FIELDS
                                    if old_target[k] is not None and new_target[k] is not None
                                    and old_target[k] != new_target[k]]
                old_unit, new_unit = old_target["units"], new_target["units"]
                if (old_unit and new_unit and old_unit != new_unit
                        and (old_unit in PERCENT_UNITS or new_unit in PERCENT_UNITS)):
                    target_conflicts.append("units")
            if not target_conflicts:
                same_commitments += 1
            else:
                # A different target on the same source indicator is an unmatched
                # commitment on each side, rather than one shared commitment.
                conflicting_targets += 1
            if changes:
                differences.append({"status": "material_fields_changed", "left": row_left, "right": row_right,
                                    "changes": changes, "target_commitment_conflicts": target_conflicts})
            else:
                unchanged += 1
    commitment_union = union + conflicting_targets
    return {"left": left["run"], "right": right["run"], "shared": shared,
            "same_commitments": same_commitments, "commitment_union": commitment_union,
            "repeatability": same_commitments / commitment_union if commitment_union else None,
            "unchanged": unchanged, "union": union, "identity_overlap": shared / union if union else None,
            "material_agreement": unchanged / union if union else None, "differences": differences}


def evaluate(inventories, reference=None):
    if not inventories or len({r["run"] for r in inventories}) != len(inventories):
        raise ValueError("Select distinct saved runs")
    if len(inventories) == 1 and reference is None:
        raise ValueError("Select two runs for repeatability or one run with a reviewed reference")
    if any(r["pdfs"] != inventories[0]["pdfs"] for r in inventories):
        raise ValueError("The selected runs do not contain the same PDFs")
    pairs = []
    for left, right in combinations(inventories, 2):
        pair = compare(left, right)
        pair["by_kind"] = {kind: {k: v for k, v in compare(left, right, kind=kind).items()
                                 if k != "differences"} for kind in SHEETS}
        pair["different_controls"] = [k for k in left["controls"] if left["controls"][k] != right["controls"].get(k)]
        pairs.append(pair)
    blockers = []
    if not pairs:
        blockers.append("Repeatability was not measured because only one run was supplied.")
    if any(p["different_controls"] for p in pairs):
        blockers.append("The saved runs have different controls.")
    if any(r["cross_run_responses"] or r["reused_policy_stages"] for r in inventories):
        blockers.append("At least one run reused another run's policy stages or responses.")
    if any(not r["policy_coverage_proven"] for r in inventories):
        blockers.append("At least one run lacks completed policy coverage or omission closure.")
    agreement = (all(
        p["repeatability"] is not None and (
            p["repeatability"] > THRESHOLD or (
                p["commitment_union"] >= MIN_COMMITMENTS_FOR_ONE_MISS
                and p["commitment_union"] - p["same_commitments"] == 1
            )
        )
        for p in pairs
    ) if pairs else None)
    quality = None
    if reference is not None:
        if reference.get("reviewed") is not True or reference.get("pdfs") != inventories[0]["pdfs"]:
            raise ValueError("Reference must be reviewed and bound to the same PDFs")
        for row in reference["rows"]:
            identity = {k: row[k] for k in ("kind", "pdf_sha256", "pdf_pages", "anchor")}
            if (row["pdf_sha256"] not in reference["pdfs"] or digest(identity) != row["key"]
                    or set(row["facts"]) != set(FIELDS[row["kind"]])):
                raise ValueError("A reference row has an invalid source identity or material fields")
        quality = []
        for run in inventories:
            score = compare(reference, run)
            same = score["unchanged"]
            precision = same / len(run["rows"]) if run["rows"] else 0
            recall = same / len(reference["rows"]) if reference["rows"] else 0
            quality.append({"run": run["run"], "precision": precision, "recall": recall,
                            "passed": min(precision, recall) >= THRESHOLD, "differences": score["differences"]})
    reference_passed = all(item["passed"] for item in quality) if quality is not None else None
    return {"threshold": THRESHOLD, "minimum_commitments_for_one_miss": MIN_COMMITMENTS_FOR_ONE_MISS,
            "eligible": not blockers, "eligibility_blockers": blockers,
            "agreement_passed": agreement, "reference_passed": reference_passed,
            "certified": bool(not blockers and agreement),
            "pairs": pairs, "reference_comparison": quality, "runs": inventories}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--require-pass", action="store_true",
                        help="Return exit code 1 unless the repeatability gate passes.")
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Choose a new report path")
    if any(run.resolve() in args.report.resolve().parents for run in args.runs):
        parser.error("Write the report outside the saved runs")
    report = evaluate([load_run_inventory(path) for path in args.runs],
                      read_json(args.reference) if args.reference else None)
    atomic_json(args.report, report)
    for pair in report["pairs"]:
        score = pair["repeatability"]
        print(f"{pair['left']} vs {pair['right']} | "
              + (f"{score:.1%} repeatability ({pair['same_commitments']}/{pair['commitment_union']} commitments)"
                 if score is not None else "No comparable commitments"))
        for kind, result in pair["by_kind"].items():
            if result["commitment_union"]:
                print(f"  {kind.capitalize()} {result['repeatability']:.1%} "
                      f"({result['same_commitments']}/{result['commitment_union']})")
    if report["reference_passed"] is not None:
        print("Reviewed reference check passed" if report["reference_passed"] else "Reviewed reference check failed")
    if not report["pairs"]:
        print("Repeatability was not measured")
    print("Repeatability gate passed" if report["certified"] else "Repeatability gate not passed")
    return int(args.require_pass and not report["certified"])


if __name__ == "__main__":
    raise SystemExit(main())
