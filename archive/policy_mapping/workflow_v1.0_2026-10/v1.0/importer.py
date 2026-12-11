"""Freeze extracted content as whole, source-bound policy-analysis pages.

Import performs no policy interpretation or content repair. The PDF-content
document stays authoritative; page text is only a deterministic transport view.
"""

from copy import deepcopy
import json
from pathlib import Path
import re
import shutil

from audit_logging import sanitize_for_audit
from model_extraction_benchmark.storage import atomic_json, digest, utc_now
from pdf_content_benchmark.schemas import DocumentContent


VERSION = "policy-content-import-v1"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _local_file(directory, reference):
    path = (directory / reference).resolve()
    if not path.is_relative_to(directory.resolve()):
        raise ValueError("Source references must stay inside the selected extraction directory")
    return path


def _load(path):
    supplied = Path(path).resolve()
    handoff = None
    if supplied.name == "agent-input.json":
        handoff = _read(supplied)
        if handoff.get("schema_version") != "pdf-content-handoff-v1":
            raise ValueError("Unsupported PDF-content handoff version")
        reference = handoff.get("authoritative_document", {})
        if not reference.get("file") or not reference.get("sha256"):
            raise ValueError("The handoff lacks its authoritative assembled-document hash")
        assembled = _local_file(supplied.parent, reference["file"])
    elif supplied.name == "assembled.json":
        assembled = supplied
        sibling = supplied.parent / "agent-input.json"
        if sibling.is_file():
            handoff = _read(sibling)
    else:
        raise ValueError("Select an authoritative assembled.json or agent-input.json file")
    raw = _read(assembled)
    DocumentContent.model_validate(raw, strict=True)
    if not _SHA256.fullmatch(raw["pdf_sha256"]):
        raise ValueError("The original PDF SHA-256 is missing or invalid")
    if handoff is not None:
        if handoff.get("schema_version") != "pdf-content-handoff-v1":
            raise ValueError("Unsupported PDF-content handoff version")
        reference = handoff.get("authoritative_document", {})
        if reference.get("sha256") != digest(raw):
            raise ValueError("The assembled document differs from the recorded handoff SHA-256")
        expected = [(p["pdf_page_number"], b["block_id"], digest(b))
                    for p in raw["pages"] for b in p["blocks"]]
        actual = [(c["pdf_page_number"], i["block_ref"], digest(i["block"]))
                  for c in handoff.get("chunks", []) for i in c["items"]]
        if actual != expected:
            raise ValueError("The handoff changed, omitted, duplicated or reordered content blocks")
        document_metadata = {k: v for k, v in raw.items() if k != "pages"}
        if handoff.get("document") != document_metadata:
            raise ValueError("The handoff document identity differs from the assembled document")
    return supplied, assembled, raw, handoff


def _diagnostics(directory, handoff):
    result = {}
    if handoff:
        for row in handoff.get("pages", []):
            result[str(row["pdf_page_number"])] = {
                "content_checks_passed": row.get("content_checks_passed"),
                "warnings": list(row.get("warnings", [])),
                "blocking_diagnostics": list(row.get("blocking_diagnostics", [])),
            }
    workflow = directory / "workflow.json"
    if workflow.is_file():
        for number, row in _read(workflow).get("delivery_assessments", {}).items():
            target = result.setdefault(str(number), {"warnings": [], "blocking_diagnostics": []})
            target["content_checks_passed"] = row.get("ready", target.get("content_checks_passed"))
            for source_key, target_key in (("warnings", "warnings"), ("blockers", "blocking_diagnostics")):
                target[target_key] = list(dict.fromkeys([*target[target_key], *row.get(source_key, [])]))
    return sanitize_for_audit(result)


def _warnings(document, diagnostics):
    warnings = ["Extraction is best available; zero omissions are not certified."]
    for page in document["pages"]:
        number = page["pdf_page_number"]
        if page["status"] != "complete":
            warnings.append(f"PDF p. {number}: extraction status {page['status']}")
        notes = [*page["uncertainty_notes"]]
        for block in page["blocks"]:
            notes.extend(block["uncertainty_notes"])
            if block["table"]:
                notes.extend(block["table"]["uncertainty_notes"])
                notes.extend(note for cell in block["table"]["cells"] for note in cell["uncertainty_notes"])
            notes.extend(block.get("estimated_chart_values", []))
        diagnostic = diagnostics.get(str(number), {})
        notes.extend(diagnostic.get("warnings", []))
        notes.extend(diagnostic.get("blocking_diagnostics", []))
        warnings.extend(f"PDF p. {number}: {note}" for note in dict.fromkeys(notes))
    return list(dict.fromkeys(warnings))


def _run_metadata(directory):
    path = directory / "run.json"
    if not path.is_file():
        return {"model": "unrecorded", "provider": "unrecorded", "timestamp": ""}
    data = _read(path)
    models = data.get("requested_models", [])
    if isinstance(models, dict):
        models = list(models.values())
    names, providers = [], []
    for item in models:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            item = item.get("catalog", item)
            names.append(item.get("model_id") or item.get("model") or item.get("name") or "unrecorded")
            if item.get("provider"):
                providers.append(item["provider"])
    model = "+".join(dict.fromkeys(names)) or directory.name
    if not providers:
        providers = ["claude" if "claude" in model.lower() else "openai" if "gpt-" in model.lower() else "unrecorded"]
    return {"model": model, "provider": "+".join(dict.fromkeys(providers)),
            "timestamp": data.get("timestamp", ""), "run_id": data.get("run_id", directory.name),
            "benchmark_version": data.get("benchmark_version", ""), "extraction_run_status": data.get("status", "")}


def discover_sources(root: Path):
    """List saved deliverables without traversing raw-call or reproduction trees."""
    root = Path(root)
    patterns = ("assembled.json", "*/assembled.json", "batches/*/documents/*/*/assembled.json",
                "*/documents/*/*/assembled.json", "documents/*/*/assembled.json")
    paths = {p.resolve() for pattern in patterns for p in root.glob(pattern) if p.is_file()}
    rows = []
    for path in paths:
        try:
            _, assembled, document, handoff = _load(path)
            diagnostics = _diagnostics(assembled.parent, handoff)
            warnings = _warnings(document, diagnostics)
            present = {p["pdf_page_number"] for p in document["pages"]}
            missing = sorted(set(range(1, document["total_pdf_pages"] + 1)) - present)
            warnings.extend(f"PDF p. {n}: missing from extraction" for n in missing)
            partial = bool(missing or any(p["status"] != "complete" for p in document["pages"]) or
                           any(d.get("blocking_diagnostics") or d.get("content_checks_passed") is False
                               for d in diagnostics.values()))
            warning_pages = len({int(re.search(r"PDF p\. (\d+)", w).group(1))
                                 for w in warnings if re.search(r"PDF p\. (\d+)", w)})
            metadata = _run_metadata(assembled.parent)
            row = {"path": str(path), "filename": document["filename"], "document_id": document["document_id"],
                   "pdf_sha256": document["pdf_sha256"], "content_sha256": digest(document),
                   "total_pdf_pages": document["total_pdf_pages"], "pages": document["total_pdf_pages"],
                   "status": "partial" if partial else "complete", "warnings": warnings,
                   "warning_pages": warning_pages, **metadata}
            row["label"] = (f"{row['filename']} · {row['provider']} / {row['model']} · "
                            f"{row['total_pdf_pages']} pages · {row['timestamp'] or path.parent.name}")
            rows.append(row)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            rows.append({"path": str(path), "filename": path.parent.name, "status": "invalid",
                         "warnings": [str(sanitize_for_audit(str(exc)))], "errors": [str(sanitize_for_audit(str(exc)))],
                         "pages": 0, "total_pdf_pages": 0, "pdf_sha256": "", "model": "unrecorded",
                         "provider": "unrecorded", "timestamp": "", "warning_pages": 0,
                         "label": f"Invalid extraction · {path.parent.name}"})
    return sorted(rows, key=lambda r: (r.get("timestamp", ""), r["path"]), reverse=True)


def _page_view(page):
    pieces, block_rows, offset = [], [], 0
    for block in sorted(page["blocks"], key=lambda b: b["reading_order"]):
        parts = [block["text"]] if block["text"] else []
        for item in block["list_items"]:
            if item and item not in block["text"].splitlines():
                parts.append(item)
        cell_rows = []
        if block["table"]:
            table = block["table"]
            cells = sorted(table["cells"], key=lambda c: (c["row"], c["column"]))
            for row in range(table["row_count"]):
                values = [cell["text"] for cell in cells if cell["row"] == row]
                if values:
                    parts.append(" | ".join(values))
            cell_rows = [{"cell_ref": f"{block['block_id']}:R{c['row']}C{c['column']}",
                          **deepcopy(c)} for c in cells]
        text = "\n".join(parts)
        if pieces:
            offset += 2
        start = offset
        pieces.append(text)
        offset += len(text)
        block_rows.append({"block_id": block["block_id"], "block_sha256": digest(block),
                           "pdf_page_number": page["pdf_page_number"], "reading_order": block["reading_order"],
                           "block_type": block["block_type"], "text_start": start, "text_end": offset,
                           "extraction_method": block["extraction_method"], "bbox": deepcopy(block["bbox"]),
                           "source_region_ids": list(block["source_region_ids"]),
                           "source_image_ref": block["source_image_ref"],
                           "uncertainty_notes": list(block["uncertainty_notes"]), "table_cells": cell_rows})
    return "\n\n".join(pieces), block_rows


def import_documents(paths: list[Path], destination: Path):
    """Import explicit variants; reject selecting two variants of the same PDF."""
    if not paths:
        raise ValueError("Select at least one extracted document")
    destination = Path(destination).resolve()
    if (destination / "imported.json").exists():
        raise FileExistsError("The imported-document checkpoint already exists")
    loaded, identities = [], set()
    # Validate every input and duplicate before writing any checkpoint files.
    for path in paths:
        item = _load(path)
        pdf_hash = item[2]["pdf_sha256"]
        if pdf_hash in identities:
            raise ValueError("The same original PDF SHA-256 was selected twice; choose one extraction variant per document")
        source_pdf = item[1].parent / "source.pdf"
        if source_pdf.is_file() and digest(source_pdf.read_bytes()) != pdf_hash:
            raise ValueError("The saved source PDF does not match the extraction PDF SHA-256")
        identities.add(pdf_hash)
        loaded.append(item)
    documents, combined_warnings = [], []
    destination.mkdir(parents=True, exist_ok=True)
    for index, (supplied, assembled, original, handoff) in enumerate(loaded, 1):
        source_id = f"D{index:03d}"
        directory = destination / "documents" / source_id
        directory.mkdir(parents=True, exist_ok=False)
        document = deepcopy(original)
        diagnostics = _diagnostics(assembled.parent, handoff)
        pages = {p["pdf_page_number"]: p for p in document["pages"]}
        missing = sorted(set(range(1, document["total_pdf_pages"] + 1)) - set(pages))
        for number in missing:
            pages[number] = {"schema_version": "pdf-content-v1", "pdf_page_number": number,
                             "printed_page_label": None, "status": "failed", "blocks": [],
                             "uncertainty_notes": ["Page is missing from the selected extraction; no content was invented."]}
        document["pages"] = [pages[number] for number in range(1, document["total_pdf_pages"] + 1)]
        DocumentContent.model_validate(document, strict=True)
        warnings = _warnings(document, diagnostics)
        assets = []
        for page in document["pages"]:
            for block in page["blocks"]:
                reference = block["source_image_ref"]
                if not reference:
                    continue
                if Path(reference).suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".jp2"}:
                    raise ValueError("A source image reference must identify an image file")
                source = _local_file(assembled.parent, reference)
                target = _local_file(directory, reference)
                if not source.is_file():
                    warnings.append(f"PDF p. {page['pdf_page_number']}: referenced image unavailable: {reference}")
                    continue
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
                    assets.append({"reference": reference, "sha256": digest(target.read_bytes())})
        source_pdf = assembled.parent / "source.pdf"
        source_pdf_path = None
        if source_pdf.is_file():
            if digest(source_pdf.read_bytes()) != document["pdf_sha256"]:
                raise ValueError("The saved source PDF does not match the extraction PDF SHA-256")
            frozen_pdf = directory / "source.pdf"
            shutil.copyfile(source_pdf, frozen_pdf)
            if digest(frozen_pdf.read_bytes()) != document["pdf_sha256"]:
                raise ValueError("The source PDF changed while it was being frozen")
            source_pdf_path = str(frozen_pdf)
            assets.append({"reference": "source.pdf", "sha256": document["pdf_sha256"]})
        else:
            warnings.append("Original PDF unavailable in this extraction folder; content and page provenance remain frozen.")
        from .table_context import build_header_context
        header_context = build_header_context(document, source_pdf_path, source_id)
        units, page_provenance = [], []
        for page in document["pages"]:
            number = page["pdf_page_number"]
            text, block_rows = _page_view(page)
            locator = f"PDF p. {number}"
            if page["printed_page_label"] is not None:
                locator += f"; printed p. {page['printed_page_label']}"
            page_id = f"{source_id}-P{number:05d}"
            page_warnings = [w for w in warnings if w.startswith(f"PDF p. {number}:")]
            metadata = {"document_id": document["document_id"], "pdf_sha256": document["pdf_sha256"],
                        "authoritative_pdf_page": str(number), "printed_page_label": page["printed_page_label"] or "",
                        "extraction_status": page["status"], "content_page_sha256": digest(page),
                        "content_block_refs": json.dumps([b["block_id"] for b in block_rows]),
                        "tables": json.dumps([{"block_id": b["block_id"], "text": b["text"],
                                               **b["table"]} for b in page["blocks"] if b["table"]],
                                             ensure_ascii=False),
                        "provenance_ref": f"documents/{source_id}/provenance.json#/pages/{number-1}",
                        "extraction_warnings": json.dumps(page_warnings, ensure_ascii=False)}
            if number in header_context:
                metadata['table_header_context'] = json.dumps(header_context[number], ensure_ascii=False)
            if any((block.get('visual_extraction_notes') or '').startswith('Local extraction: unverified chart')
                    for block in page['blocks']):
                metadata['visual_evidence_required'] = 'true'
            # Text is reconstructed once for the whole page. Transport chunks never
            # create coverage units; table rows remain tied to explicit cell refs.
            page_image = directory / "pdf" / "images" / f"page-{number:05d}.png"
            units.append({"unit_id": page_id, "locator": locator, "text": text, "page_number": number,
                          "section_title": "", "image_path": str(page_image) if page_image.is_file() else None,
                          "layout_sensitive": any(b["table"] is not None for b in page["blocks"]) or
                              metadata.get('visual_evidence_required') == 'true',
                          "unreadable": page["status"] in {"unreadable", "failed"}, "metadata": metadata})
            page_provenance.append({"page_id": page_id, "pdf_page_number": number,
                                    "printed_page_label": page["printed_page_label"], "status": page["status"],
                                    "content_page_sha256": digest(page), "page_text_sha256": digest(text.encode()),
                                    "warnings": page_warnings, "diagnostics": diagnostics.get(str(number), {}),
                                    "blocks": block_rows, "table_header_context": header_context.get(number, [])})
        content_path = directory / "assembled.json"
        provenance_path = directory / "provenance.json"
        original_path = directory / "selected-assembled.json"
        shutil.copyfile(assembled, original_path)
        if digest(_read(original_path)) != digest(original):
            raise ValueError("The selected assembled content changed while it was being frozen")
        atomic_json(content_path, document)
        provenance = {"schema_version": VERSION, "source_id": source_id,
                      "selected_path": str(supplied), "source_content_path": str(assembled),
                      "source_file_sha256": digest(assembled.read_bytes()), "source_content_sha256": digest(original),
                      "source_snapshot_file": "selected-assembled.json",
                      "content_sha256": digest(document), "pdf_sha256": document["pdf_sha256"],
                      "missing_source_pages": missing, "assets": assets, "pages": page_provenance,
                      "page_text_is_transport_view": True, "policy_interpretation_performed": False}
        atomic_json(provenance_path, provenance)
        errors = [f"PDF p. {p['pdf_page_number']}: extraction status {p['status']}"
                  for p in document["pages"] if p["status"] in {"failed", "unreadable"}]
        unresolved = any(row.get("blocking_diagnostics") or row.get("content_checks_passed") is False
                         for row in diagnostics.values())
        status = "partial" if unresolved or any(p["status"] != "complete" for p in document["pages"]) else "complete"
        entry = {"source_id": source_id, "document_id": document["document_id"], "filename": document["filename"],
                 "pdf_sha256": document["pdf_sha256"], "content_sha256": digest(document),
                 "source_content_sha256": digest(original), "total_pdf_pages": document["total_pdf_pages"],
                 "content_path": str(content_path), "provenance_path": str(provenance_path),
                 "source_pdf_path": source_pdf_path, "units": units, "status": status, "errors": errors,
                 "warnings": warnings, "missing_page_numbers": missing, "zero_omissions_certified": False,
                 **_run_metadata(assembled.parent)}
        documents.append(entry)
        combined_warnings.extend(f"{source_id}: {w}" for w in warnings)
    result = {"schema_version": VERSION, "created_at": utc_now(), "documents": documents,
              "warnings": combined_warnings, "partial": any(d["status"] != "complete" for d in documents),
              "content_is_untrusted_data": True, "one_pdf_page_per_coverage_unit": True,
              "source_hashes": {d["source_id"]: {"pdf_sha256": d["pdf_sha256"],
                                                "content_sha256": d["content_sha256"]} for d in documents}}
    # Only strict content and an explicit allowlist of diagnostic/run metadata are
    # persisted: API calls, credentials and arbitrary run configuration are excluded.
    atomic_json(destination / "imported.json", result)
    return result
