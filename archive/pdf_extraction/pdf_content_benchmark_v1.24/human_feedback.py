"""Replay source-bound human decisions without changing raw model results.

These decisions close a flagged review queue. They do not create an independently
reviewed reference or certify every evaluation dimension of a page.
"""
from copy import deepcopy

from .assembly import assemble_document
from .evaluation import page_text, tokens
from .schemas import DocumentContent
from .storage import digest

FEEDBACK_VERSION = "pdf-content-scoped-human-feedback-v1"
OUTPUT_VERSION = "human-feedback-page-repairs-v1"


def _split_list(page, operation):
    block = next(b for b in page["blocks"] if b["block_id"] == operation["block_id"])
    labels = operation["labels"]
    items = block["list_items"]
    if (block["block_type"] != "list" or block["table"] is not None
            or not labels or len(items) != len(labels)
            or block["text"] != "\n".join(items)
            or any(not text.startswith(label + " ") for label, text in zip(labels, items))):
        raise ValueError("Paragraph split differs from the reviewed literal list")
    paragraphs = []
    for label, text in zip(labels, items):
        paragraph = deepcopy(block)
        paragraph.update(block_id=f"{block['block_id']}-human-{label}",
                         block_type="paragraph", text=text, list_items=[], bbox=None)
        # Parent region references remain available. No per-item box is guessed.
        paragraphs.append(paragraph)
    index = page["blocks"].index(block)
    page["blocks"][index:index + 1] = paragraphs


def _table_title(page, operation):
    block = next(b for b in page["blocks"] if b["block_id"] == operation["block_id"])
    table = block["table"]
    if table is None or block["text"] or table["row_count"] <= 1:
        raise ValueError("Table title requires an existing separate first banner row")
    banner = sorted([c for c in table["cells"] if c["row"] == 0], key=lambda c: c["column"])
    columns = [i for cell in banner for i in range(cell["column"], cell["column"] + cell["column_span"])]
    if (not banner or any(c["row_span"] != 1 for c in banner)
            or columns != list(range(table["column_count"]))
            or " ".join(c["text"] for c in banner) != operation["text"]):
        raise ValueError("Title differs from the literal reviewed table banner")
    title = deepcopy(block)
    title.update(block_id=operation["title_block_id"], block_type="title", table=None,
                 text=operation["text"], bbox=None, list_items=[], heading_level=None)
    table["cells"] = [{**deepcopy(cell), "row": cell["row"] - 1}
                      for cell in table["cells"] if cell["row"] > 0]
    table["row_count"] -= 1
    index = page["blocks"].index(block)
    page["blocks"].insert(index, title)


def _set_block_structure(page, operation):
    block = next(b for b in page["blocks"] if b["block_id"] == operation["block_id"])
    if (block["block_type"] != operation["expected_block_type"]
            or block["text"] != operation["expected_text"]
            or block["table"] is not None or block["list_items"]
            or operation["block_type"] not in {"heading", "title", "paragraph", "footnote"}
            or tokens(operation["text"]) != tokens(block["text"])):
        raise ValueError("Block structure correction differs from the reviewed literal content")
    block.update(block_type=operation["block_type"], text=operation["text"],
                 heading_level=operation["heading_level"])


def replay_feedback(prior_document, prior_manifest, feedback):
    """Validate feedback bindings, derive corrected pages, then copy whole pages."""
    DocumentContent.model_validate(prior_document, strict=True)
    if (feedback["version"] != FEEDBACK_VERSION
            or feedback["source_pdf_sha256"] != prior_document["pdf_sha256"]
            or feedback["base_document_sha256"] != digest(prior_document)
            or prior_manifest["assembled_document_sha256"] != digest(prior_document)
            or feedback["scope"] != "flagged_review_queue_only"):
        raise ValueError("Human feedback differs from the reviewed document or scope")
    if not feedback["reviewer"] or not feedback["received_at"]:
        raise ValueError("Human feedback requires its reviewer and receipt time")
    numbers = [r["pdf_page_number"] for r in feedback["pages"]]
    if (not numbers or len(set(numbers)) != len(numbers)
            or any(type(n) is not int or n not in prior_manifest["unresolved_pages"] for n in numbers)):
        raise ValueError("Human feedback must identify distinct pending actual PDF pages")
    revised = deepcopy(prior_document)
    by_number = {p["pdf_page_number"]: p for p in revised["pages"]}
    corrected = []
    for review in feedback["pages"]:
        number = review["pdf_page_number"]
        page = by_number[number]
        if (review["source_page_sha256"] != digest(page) or not review["verbatim_feedback"]
                or review["decision"] not in {"accept_selected_page", "apply_structural_correction"}):
            raise ValueError("Human decision differs from the selected source page")
        before = tokens(page_text(page))
        operations = review["operations"]
        if review["decision"] == "apply_structural_correction" and not operations:
            raise ValueError("Structural correction requires an explicit operation")
        for operation in operations:
            action = operation["action"]
            if action == "split_list_paragraphs":
                _split_list(page, operation)
            elif action == "promote_table_banner":
                _table_title(page, operation)
            elif action == "set_block_structure":
                _set_block_structure(page, operation)
            elif action == "confirm_block_text":
                block = next(b for b in page["blocks"] if b["block_id"] == operation["block_id"])
                if (block["text"] != operation["text"]
                        or ("block_type" in operation and block["block_type"] != operation["block_type"])):
                    raise ValueError("Confirmed block differs from its existing wording or type")
            else:
                raise ValueError("Unsupported human feedback operation: " + action)
        for index, block in enumerate(page["blocks"]):
            block["reading_order"] = index
        if tokens(page_text(page)) != before:
            raise ValueError("Structural correction changed, omitted or duplicated literal content")
        if digest(page) != review["source_page_sha256"]:
            corrected.append(number)
    DocumentContent.model_validate(revised, strict=True)
    candidates = {"prior": deepcopy(prior_document), "human-corrected": revised}
    reviews = {r["pdf_page_number"]: r for r in feedback["pages"]}
    selections = {}
    for row in prior_manifest["pages"]:
        number = row["pdf_page_number"]
        review = reviews.get(number)
        selections[number] = {
            "candidate_id": "human-corrected" if number in corrected else "prior",
            "accepted": True if review else row["accepted"],
            "reason": ("Human review queue decision: " + review["verbatim_feedback"]
                       if review else row["reason"]),
            "verification": "scoped-human-feedback" if review else row.get("verification") or "prior",
        }
    result = assemble_document(prior_document, candidates, selections)
    return {**result, "candidates": candidates, "human_feedback_pages": sorted(numbers),
            "human_corrected_pages": sorted(corrected)}
