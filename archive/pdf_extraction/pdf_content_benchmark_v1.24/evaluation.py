"""Segmentation-independent reference agreement and editable page reviews."""

from collections import Counter
from difflib import SequenceMatcher
import json
import re

from .schemas import DocumentContent
from .storage import digest

SCORER_VERSION = "page-text-table-agreement-v1"
REVIEW_FIELDS = ("text_fidelity", "missing_content", "invented_content", "reading_order", "table_structure", "page_accuracy")


def block_text(block):
    if block.get("table") is not None:
        cells = sorted(block["table"]["cells"], key=lambda c: (c["row"], c["column"]))
        return "\n".join(c["text"] for c in cells)
    if block.get("list_items") and not block.get("text"):
        return "\n".join(block["list_items"])
    return block.get("text", "")


def page_text(page):
    return "\n".join(block_text(b) for b in sorted(page.get("blocks", []), key=lambda b: b["reading_order"]))


def tokens(text):
    # Preserve case, accents, punctuation and numeric notation. Ignore only whitespace.
    return re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE)


def load_reference(content, filename="reference.json"):
    value = json.loads(content)
    if not isinstance(value, dict):
        raise ValueError("Reference must be a JSON object")
    doc = DocumentContent.model_validate(value.get("document", value)).model_dump(mode="json")
    pages = value.get("reviewed_pages", [p["pdf_page_number"] for p in doc["pages"]])
    present = {p["pdf_page_number"] for p in doc["pages"]}
    if not isinstance(pages, list) or not pages or any(type(p) is not int or p not in present for p in pages):
        raise ValueError("reviewed_pages must identify nonempty reference pages present in document")
    if len(set(pages)) != len(pages):
        raise ValueError("Duplicate reviewed pages")
    return {"document": doc, "reviewed_pages": sorted(pages), "metadata": value.get("metadata", {}),
        "filename": filename, "sha256": digest(content)}


def table_agreement(prediction, reference):
    remaining = [b["table"] for b in prediction.get("blocks", []) if b.get("table")]
    gold = [b["table"] for b in reference.get("blocks", []) if b.get("table")]
    if not gold and not remaining:
        return None, []
    rows = []
    matches = 0
    for index, table in enumerate(gold):
        expected = Counter(token for cell in table["cells"] for token in tokens(cell["text"]))
        scored = []
        for i, candidate in enumerate(remaining):
            actual = Counter(token for cell in candidate["cells"] for token in tokens(cell["text"]))
            shared = sum((expected & actual).values())
            score = 2 * shared / (sum(expected.values()) + sum(actual.values())) if expected or actual else 1.0
            scored.append((score, i))
        best = max(scored, default=(0, -1))
        candidate = remaining.pop(best[1]) if best[0] >= 0.5 and best[1] >= 0 else None

        def structure(t):
            if t is None:
                return None
            return (t["row_count"], t["column_count"], sorted((c["row"], c["column"], c["row_span"],
                c["column_span"], c["is_header"], tokens(c["text"])) for c in t["cells"]))

        exact = structure(table) == structure(candidate)
        matches += exact
        rows.append({"reference_table_index": index, "text_overlap": best[0], "structure_and_cells_exact": exact})
    extra = len(remaining)
    rows.extend({"reference_table_index": None, "text_overlap": None, "structure_and_cells_exact": False,
        "note": "Unmatched extracted table"} for _ in remaining)
    return matches / (len(gold) + extra), rows


def evaluate(document, reference=None):
    reviews = [{"pdf_page_number": p["pdf_page_number"], **{k: "Unreviewed" for k in REVIEW_FIELDS},
        "review_notes": ""} for p in document["pages"]]
    metrics = {"scorer_version": SCORER_VERSION, "basis": "No human-reviewed reference supplied" if reference is None
        else "Automatic agreement with supplied reviewed pages; mismatches require human review",
        "block_count_is_completeness": False, "reviewed_reference_pages": None,
        "exact_text_page_rate": None, "ordered_token_similarity": None,
        "missing_reference_tokens": None, "extra_extracted_tokens": None,
        "token_recall": None, "token_precision": None, "table_structure_exact_rate": None,
        "page_reference_accuracy": None, "printed_page_label_accuracy": None}
    if reference is None:
        return {"metrics": metrics, "pages": [], "human_reviews": reviews}
    predicted = {p["pdf_page_number"]: p for p in document["pages"]}
    gold = {p["pdf_page_number"]: p for p in reference["document"]["pages"]
        if p["pdf_page_number"] in reference["reviewed_pages"]}
    # Token windows measure whether shared phrases were assigned to correct pages.
    def windows(sequence):
        n = min(5, len(sequence))
        return Counter(tuple(sequence[i:i+n]) for i in range(len(sequence)-n+1)) if n else Counter()

    rows = []
    all_expected, all_actual = Counter(), Counter()
    expected_windows, actual_windows = Counter(), Counter()
    correctly_paged = 0
    table_rates = []
    for number, page in sorted(gold.items()):
        actual = predicted.get(number, {"blocks": [], "printed_page_label": None, "status": "failed"})
        a, b = tokens(page_text(actual)), tokens(page_text(page))
        ac, bc = Counter(a), Counter(b)
        aw, bw = windows(a), windows(b)
        correctly_paged += sum((aw & bw).values())
        actual_windows.update(aw)
        expected_windows.update(bw)
        all_expected.update(bc)
        all_actual.update(ac)
        shared = sum((ac & bc).values())
        rate, tables = table_agreement(actual, page)
        if rate is not None:
            table_rates.append(rate)
        matcher = SequenceMatcher(None, b, a, autojunk=False)
        differences = [{"kind": kind, "reference_tokens": b[i:j], "extracted_tokens": a[k:l]}
            for kind, i, j, k, l in matcher.get_opcodes() if kind != "equal"]
        rows.append({"pdf_page_number": number, "status": actual["status"], "exact_text": a == b,
            "ordered_token_similarity": matcher.ratio(), "reference_tokens": len(b), "extracted_tokens": len(a),
            "missing_reference_tokens": len(b)-shared, "extra_extracted_tokens": len(a)-shared,
            "table_structure_exact_rate": rate, "table_comparisons": tables,
            "printed_page_label_exact": actual.get("printed_page_label") == page.get("printed_page_label"),
            "text_differences": differences})
    # Count tokens within each page; moving content to another page remains an error.
    missing = sum(r["missing_reference_tokens"] for r in rows)
    extra = sum(r["extra_extracted_tokens"] for r in rows)
    expected_count, actual_count = sum(all_expected.values()), sum(all_actual.values())
    globally_shared = sum((expected_windows & actual_windows).values())
    metrics.update(reviewed_reference_pages=len(rows), exact_text_page_rate=sum(r["exact_text"] for r in rows)/len(rows),
        ordered_token_similarity=sum(r["ordered_token_similarity"] for r in rows)/len(rows),
        missing_reference_tokens=missing, extra_extracted_tokens=extra,
        token_recall=(expected_count-missing)/expected_count if expected_count else None,
        token_precision=(actual_count-extra)/actual_count if actual_count else None,
        table_structure_exact_rate=sum(table_rates)/len(table_rates) if table_rates else None,
        page_reference_accuracy=correctly_paged/globally_shared if globally_shared else None,
        printed_page_label_accuracy=sum(r["printed_page_label_exact"] for r in rows)/len(rows))
    return {"metrics": metrics, "pages": rows, "human_reviews": reviews,
        "limitations": "Token and table disagreement are review signals, not proof of missing/invented content. "
            "Whitespace is ignored; wording, case, punctuation and numbers are preserved. Scores cover reviewed pages only. "
            "Page accuracy measures shared token windows. Repeated phrases can be ambiguous."}
