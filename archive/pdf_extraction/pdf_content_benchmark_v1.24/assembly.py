"""Assemble explicitly selected PDF pages without rewriting extracted content.

The existing DocumentContent JSON remains authoritative. Acceptance and source
lineage live in a separate manifest so copying a page never changes its wording,
tables, reading order, geometry, source references, status, or uncertainty notes.
This module does not call a model or infer which extraction is correct.
"""

from copy import deepcopy

from . import SCHEMA_VERSION
from .schemas import DocumentContent
from .storage import digest


ASSEMBLY_VERSION = "pdf-content-assembly-v1"
_DOCUMENT_FIELDS = (
    "document_id", "filename", "pdf_sha256", "total_pdf_pages", "bbox_coordinate_system",
)
_SELECTION_FIELDS = {"candidate_id", "accepted", "reason", "verification"}


def _document_envelope(metadata):
    if not isinstance(metadata, dict):
        raise ValueError("Document metadata must be a dictionary")
    missing = [key for key in _DOCUMENT_FIELDS if key not in metadata]
    if missing:
        raise ValueError("Document metadata is missing: " + ", ".join(missing))
    if metadata.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION:
        raise ValueError("Document schema version is incompatible")
    if type(metadata["total_pdf_pages"]) is not int or metadata["total_pdf_pages"] < 1:
        raise ValueError("Document total_pdf_pages must be a positive integer")
    for key in _DOCUMENT_FIELDS:
        if key != "total_pdf_pages" and (
            not isinstance(metadata[key], str) or not metadata[key].strip()
        ):
            raise ValueError(f"Document metadata {key} must be a nonempty string")
    return {
        "schema_version": SCHEMA_VERSION,
        **{key: deepcopy(metadata[key]) for key in _DOCUMENT_FIELDS},
        "pages": [],
    }


def _failed_page(number, message, source_page=None):
    notes = deepcopy(source_page["uncertainty_notes"]) if source_page else []
    notes.append(message)
    return {
        "schema_version": SCHEMA_VERSION,
        "pdf_page_number": number,
        "printed_page_label": source_page["printed_page_label"] if source_page else None,
        "status": "failed",
        "blocks": [],
        "uncertainty_notes": notes,
    }


def _selection(selection, number, candidates):
    if not isinstance(selection, dict):
        raise ValueError(f"Selection for PDF page {number} must be one dictionary")
    unknown = set(selection) - _SELECTION_FIELDS
    if unknown:
        raise ValueError(f"Unknown selection fields on PDF page {number}: {sorted(unknown)}")
    candidate_id = selection.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id:
        raise ValueError(f"PDF page {number} requires one candidate_id")
    if candidate_id not in candidates:
        raise ValueError(f"Unknown candidate_id {candidate_id!r} on PDF page {number}")
    if type(selection.get("accepted")) is not bool:
        raise ValueError(f"PDF page {number} accepted must be explicitly true or false")
    if not isinstance(selection.get("reason"), str) or not selection["reason"].strip():
        raise ValueError(f"PDF page {number} requires a nonempty acceptance/review reason")
    if "verification" in selection and not isinstance(selection["verification"], str):
        raise ValueError(f"PDF page {number} verification must be a string")
    return selection


def assemble_document(document_metadata: dict, candidates: dict[str, dict],
                      selections: dict[int, dict], *, require_accepted: bool = False) -> dict:
    """Copy one explicitly selected candidate page per actual PDF page.

    Every candidate must use the same document envelope and pass the existing
    strict schema. A missing selection, absent candidate page, or failed source
    page produces a failed placeholder and unresolved lineage. An unaccepted
    selected page is retained exactly as a draft candidate. Partial/unreadable
    pages may be explicitly accepted; their status and notes remain unchanged.

    The result has ``document``, ``manifest``, ``status`` and
    ``unresolved_pages``. ``require_accepted=True`` refuses any unresolved draft.
    Neither callers' inputs nor saved run files are modified. Identical inputs
    produce identical output, including manifest hashes.
    """
    envelope = _document_envelope(document_metadata)
    if not isinstance(candidates, dict):
        raise ValueError("Candidates must map candidate IDs to document dictionaries")
    if not isinstance(selections, dict):
        raise ValueError("Selections must map actual PDF page integers to selections")
    if type(require_accepted) is not bool:
        raise ValueError("require_accepted must be a boolean")
    total = envelope["total_pdf_pages"]
    for number in selections:
        if type(number) is not int or not 1 <= number <= total:
            raise ValueError(f"Selection has an invalid actual PDF page number: {number!r}")

    candidate_pages = {}
    candidate_hashes = {}
    for candidate_id, candidate in candidates.items():
        if not isinstance(candidate_id, str) or not candidate_id:
            raise ValueError("Candidate IDs must be nonempty strings")
        if not isinstance(candidate, dict):
            raise ValueError(f"Candidate {candidate_id!r} must be a document dictionary")
        # Validate without serializing back to a model: coercion or normalization
        # must never alter source pages during assembly.
        DocumentContent.model_validate(candidate, strict=True)
        for key in ("schema_version", *_DOCUMENT_FIELDS):
            if candidate[key] != envelope[key]:
                raise ValueError(f"Candidate {candidate_id!r} document metadata differs: {key}")
        candidate_pages[candidate_id] = {
            page["pdf_page_number"]: page for page in candidate["pages"]
        }
        candidate_hashes[candidate_id] = digest(candidate)

    pages = []
    lineage = []
    unresolved = []
    for number in range(1, total + 1):
        selection = selections.get(number)
        candidate_id = None
        source_page = None
        requested_accepted = False
        reason = "No page version has been selected."
        verification = None
        resolution_note = None
        if selection is None:
            resolution_note = f"Assembly unresolved: no version selected for actual PDF page {number}."
        else:
            selection = _selection(selection, number, candidates)
            candidate_id = selection["candidate_id"]
            requested_accepted = selection["accepted"]
            reason = selection["reason"]
            verification = selection.get("verification")
            source_page = candidate_pages[candidate_id].get(number)
            if source_page is None:
                resolution_note = (
                    f"Assembly unresolved: candidate {candidate_id!r} has no output for actual PDF page {number}."
                )
            elif source_page["status"] == "failed":
                resolution_note = (
                    f"Assembly unresolved: candidate {candidate_id!r} failed on actual PDF page {number}; "
                    "a failed source page cannot be accepted."
                )
            elif not requested_accepted:
                resolution_note = f"Assembly unresolved: selected version for actual PDF page {number} awaits acceptance."

        copy_source = source_page is not None and source_page["status"] != "failed"
        if copy_source:
            assembled_page = deepcopy(source_page)
            if digest(assembled_page) != digest(source_page):
                raise RuntimeError(f"Source page preservation failed for PDF page {number}")
        else:
            assembled_page = _failed_page(number, resolution_note, source_page)
        accepted = copy_source and requested_accepted
        if not accepted:
            unresolved.append(number)
        pages.append(assembled_page)
        lineage.append({
            "pdf_page_number": number,
            "candidate_id": candidate_id,
            "source_document_sha256": candidate_hashes.get(candidate_id),
            "source_page_sha256": digest(source_page) if source_page is not None else None,
            "assembled_page_sha256": digest(assembled_page),
            "source_status": source_page["status"] if source_page is not None else None,
            "copied_exactly": copy_source,
            "requested_accepted": requested_accepted,
            "accepted": accepted,
            "state": "accepted" if accepted else "unresolved",
            "reason": reason,
            "verification": verification,
            "resolution_note": resolution_note,
        })

    document = {**envelope, "pages": pages}
    # This also rejects block-ID collisions introduced by combining otherwise
    # valid candidates. Do not silently renumber IDs to make an invalid mix fit.
    DocumentContent.model_validate(document, strict=True)
    if [page["pdf_page_number"] for page in pages] != list(range(1, total + 1)):
        raise RuntimeError("Assembled document does not cover each actual PDF page exactly once")
    if require_accepted and unresolved:
        raise ValueError(f"Fully accepted assembly requires resolution of PDF pages: {unresolved}")
    status = "draft" if unresolved else "accepted"
    manifest = {
        "version": ASSEMBLY_VERSION,
        "schema_version": SCHEMA_VERSION,
        "pdf_sha256": envelope["pdf_sha256"],
        "document_id": envelope["document_id"],
        "total_pdf_pages": total,
        "status": status,
        "accepted_pages": [item["pdf_page_number"] for item in lineage if item["accepted"]],
        "unresolved_pages": list(unresolved),
        "candidate_document_sha256": candidate_hashes,
        "assembled_document_sha256": digest(document),
        "pages": lineage,
        "limitations": (
            "Acceptance is an explicit decision, not proof of source fidelity. "
            "Hash checks verify preservation of selected content; they cannot detect omissions in source extractions."
        ),
    }
    return {"document": document, "manifest": manifest, "status": status, "unresolved_pages": unresolved}
