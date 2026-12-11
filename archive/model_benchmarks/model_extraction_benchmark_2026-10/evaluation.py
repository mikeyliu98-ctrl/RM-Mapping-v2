"""Deterministic one-to-one reference matching and a separate human review layer.

Scores measure approximate reference agreement, not a claim of semantic truth.
Page numbers are deliberately excluded from matching so wrong pages are measured.
"""

import csv
from collections import deque
from difflib import SequenceMatcher
import io
import json
import re

from .storage import digest

REVIEW_STATUSES = ["Unreviewed", "Correct", "Partially correct", "Incorrect", "Missing", "Extra / hallucinated"]
FIELD_SETS = {
    "action": ["domain", "policy_action", "instrument_type", "atomic_measure", "evidence_quote", "source_unit_ids", "page_or_section"],
    "target": ["domain", "target_description", "target", "target_numeric_value", "units", "atomic_measure", "evidence_quote", "source_unit_ids", "page_or_section"],
}
OPTIONAL_FIELDS = ["policy_document", "publisher", "year", "by_when", "baseline_value", "baseline_year", "target_context"]


def normalized(value):
    return re.sub(r"\s+", " ", str("" if value is None else value).casefold()).strip()


def similarity(a, b):
    a, b = normalized(a), normalized(b)
    return SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


def pages_of(record):
    pages = record.get("pdf_page_numbers", record.get("pdf_page_number", record.get("source_unit_ids", record.get("page_ids", []))))
    if isinstance(pages, str):
        try:
            pages = json.loads(pages)
        except ValueError:
            pages = re.findall(r"(?:P0*)?(\d+)", pages)
    if not isinstance(pages, list):
        pages = [pages]
    result = []
    for p in pages:
        if isinstance(p, bool) or (isinstance(p, float) and not p.is_integer()):
            raise ValueError("PDF page numbers must be positive integers.")
        match = re.fullmatch(r"(?:.*-)?P0*(\d+)", str(p))
        result.append(int(match[1] if match else p))
    if any(p <= 0 for p in result):
        raise ValueError("PDF page numbers must be positive integers.")
    return sorted(set(result))


def load_reference(content: bytes, filename: str):
    suffix = filename.rsplit(".", 1)[-1].lower()
    metadata = {}
    if suffix == "json":
        payload = json.loads(content)
        if isinstance(payload, dict):
            metadata = {k: v for k, v in payload.items() if k != "records"}
            rows = payload.get("records")
        else:
            rows = payload
    elif suffix == "csv":
        rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
    elif suffix == "xlsx":
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            sheet = workbook["Reference"] if "Reference" in workbook.sheetnames else workbook.worksheets[0]
            values = iter(sheet.values)
            headers = next(values, ())
            rows = [dict(zip(headers, row)) for row in values if any(v is not None for v in row)]
        finally:
            workbook.close()
    else:
        raise ValueError("Reference must be JSON, CSV, or XLSX.")
    if not isinstance(rows, list):
        raise ValueError("Reference must contain a records list.")
    output = []
    seen_ids = set()
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Reference row {index} must be an object.")
        record = dict(row)
        kind = str(record.get("record_type", "")).lower()
        if kind not in FIELD_SETS:
            raise ValueError(f"Reference row {index}: record_type must be action or target.")
        record["record_type"] = kind
        record["evidence_quote"] = record.get("evidence_quote", record.get("evidence_span", ""))
        record["pdf_page_numbers"] = pages_of(record)
        label = record.get("policy_action" if kind == "action" else "target_description", "")
        if not label or not record["evidence_quote"] or not record["pdf_page_numbers"]:
            raise ValueError(f"Reference row {index}: description, evidence_quote and PDF pages are required.")
        record["record_id"] = str(record.get("record_id") or f"G{index:05d}")
        if record["record_id"] in seen_ids:
            raise ValueError("Reference record IDs must be unique.")
        seen_ids.add(record["record_id"])
        output.append(record)
    return {"records": output, "metadata": metadata, "filename": filename,
        "sha256": digest(content), "record_count": len(output)}


def pair_score(prediction, reference):
    if prediction["record_type"] != reference["record_type"]:
        return 0.0
    kind = prediction["record_type"]
    field = "policy_action" if kind == "action" else "target_description"
    description = similarity(prediction.get(field), reference.get(field))
    quote = similarity(prediction.get("evidence_quote"), reference.get("evidence_quote"))
    # A shared paragraph alone cannot match unrelated atomic actions in that paragraph.
    score = 0.65 * description + 0.35 * quote if description >= 0.55 else 0.0
    if kind == "target" and reference.get("target") and prediction.get("target"):
        score *= 0.6 + 0.4 * similarity(prediction["target"], reference["target"])
    return score


def match_records(predictions, references, threshold):
    """Deterministic maximum-cardinality bipartite matching above the threshold."""
    edges = {}
    for i, prediction in enumerate(predictions):
        scored = [(j, pair_score(prediction, reference)) for j, reference in enumerate(references)]
        edges[i] = sorted([(j, score) for j, score in scored if score >= threshold], key=lambda item: (-item[1], item[0]))
    matched = {}

    def augment(start):
        # Iterative augmenting paths also handle large reviewed datasets.
        queue, seen, previous = deque([start]), set(), {}
        while queue:
            i = queue.popleft()
            for j, _ in edges[i]:
                if j in seen:
                    continue
                seen.add(j)
                if j not in matched:
                    while True:
                        matched[j] = i
                        if i == start:
                            return True
                        i, j = previous[i]
                following = matched[j]
                if following not in previous and following != start:
                    previous[following] = (i, j)
                    queue.append(following)
        return False

    for i in sorted(edges, key=lambda idx: (-max((s for _, s in edges[idx]), default=0), idx)):
        augment(i)
    return sorted((i, j, pair_score(predictions[i], references[j])) for j, i in matched.items())


def evaluate(records, reference=None, calls=(), threshold=0.82):
    if not 0 < threshold <= 1:
        raise ValueError("Match threshold must be between 0 and 1.")
    predictions = [r for r in records if not r.get("duplicate_of")]
    gold = reference["records"] if reference is not None else []
    responses = [c for c in calls if c.get("response") is not None]
    metrics = {"scorer_version": "reference-agreement-v1", "match_threshold": threshold,
        "evaluation_basis": "Approximate one-to-one reference agreement" if reference is not None else "No reference supplied",
        "expected_records": len(gold) if reference is not None else None, "extracted_records": len(predictions),
        "raw_records": len(records), "duplicates": len(records) - len(predictions),
        "precision": None, "recall": None, "f1": None, "page_accuracy": None,
        "exact_quote_accuracy": None, "approximate_quote_similarity": None,
        "missing_records": None, "extra_records": None,
        "source_gate_pass_rate": sum(not r.get("source_validation_errors") for r in predictions) / len(predictions) if predictions else None,
        "schema_compliance": sum(c.get("schema_valid", False) for c in responses) / len(responses) if responses else None,
        "request_success_rate": sum(c.get("status") == "succeeded" for c in calls) / len(calls) if calls else None}
    field_rows = []
    for kind, fields in FIELD_SETS.items():
        typed = [r for r in predictions if r["record_type"] == kind]
        for field in fields + OPTIONAL_FIELDS:
            present = sum(r.get(field) is not None and r.get(field) != "" and r.get(field) != [] for r in typed)
            field_rows.append({"record_type": kind, "field": field, "required_at_extraction": field in fields,
                "populated": present, "total": len(typed), "completeness": present / len(typed) if typed else None})
    required = [r for r in field_rows if r["required_at_extraction"]]
    denominator = sum(r["total"] for r in required)
    metrics["required_field_completeness"] = sum(r["populated"] for r in required) / denominator if denominator else None
    reviews = []
    pairs = match_records(predictions, gold, threshold) if reference is not None else []
    matched_p = {i for i, _, _ in pairs}
    matched_g = {j for _, j, _ in pairs}
    page_matches, quotes, quote_similarities = [], [], []
    field_agreement = []
    for i, j, score in pairs:
        p, g = predictions[i], gold[j]
        page_match = pages_of(p) == pages_of(g)
        quote_match = normalized(p.get("evidence_quote")) == normalized(g.get("evidence_quote"))
        quote_similarity = similarity(p.get("evidence_quote"), g.get("evidence_quote"))
        page_matches.append(page_match)
        quotes.append(quote_match)
        quote_similarities.append(quote_similarity)
        reviews.append({"review_id": f"M-{p['record_id']}-{g['record_id']}", "extracted_record_id": p["record_id"],
            "reference_record_id": g["record_id"], "automatic_label": "Matched",
            "match_score": score, "pdf_page_match": page_match, "exact_quote_match": quote_match,
            "quote_similarity": quote_similarity, "review_status": "Unreviewed", "review_notes": ""})
        for field in FIELD_SETS[p["record_type"]] + OPTIONAL_FIELDS:
            if field in g:
                field_agreement.append({"extracted_record_id": p["record_id"], "reference_record_id": g["record_id"],
                    "field": field, "exact_match": normalized(p.get(field)) == normalized(g.get(field)),
                    "similarity": similarity(p.get(field), g.get(field))})
    for i, p in enumerate(predictions):
        if i not in matched_p:
            reviews.append({"review_id": f"P-{p['record_id']}", "extracted_record_id": p["record_id"],
                "reference_record_id": "", "automatic_label": "Extra" if reference is not None else "Needs review",
                "review_status": "Unreviewed", "review_notes": ""})
    for j, g in enumerate(gold):
        if j not in matched_g:
            reviews.append({"review_id": f"G-{g['record_id']}", "extracted_record_id": "",
                "reference_record_id": g["record_id"], "automatic_label": "Missing",
                "review_status": "Unreviewed", "review_notes": ""})
    if reference is not None:
        tp = len(pairs)
        precision = tp / len(predictions) if predictions else (0.0 if gold else None)
        recall = tp / len(gold) if gold else None
        metrics.update({"matched_records": tp, "precision": precision, "recall": recall,
            "f1": 2 * tp / (len(predictions) + len(gold)) if predictions or gold else None,
            "missing_records": len(gold) - tp, "extra_records": len(predictions) - tp,
            "page_accuracy": sum(page_matches) / tp if tp else None,
            "exact_quote_accuracy": sum(quotes) / tp if tp else None,
            "approximate_quote_similarity": sum(quote_similarities) / tp if tp else None})
    return {"metrics": metrics, "reviews": reviews, "field_completeness": field_rows, "field_agreement": field_agreement}
