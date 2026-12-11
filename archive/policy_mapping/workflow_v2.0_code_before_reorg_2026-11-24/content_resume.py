"""Freeze interrupted content runs and reuse only source-verified page responses."""

from concurrent.futures import as_completed
from copy import deepcopy
import json
from pathlib import Path
import shutil
import threading

from pdf_content_benchmark.schemas import PageExtraction, schema_snapshot
from pdf_content_benchmark.storage import digest as content_digest
from .storage import atomic_json, digest, read_json, utc_now


def freeze_recovery(parent, destination, documents):
    parent, destination = Path(parent).resolve(), Path(destination)
    recovered = {}
    for document in documents:
        candidates = sorted((parent / "stages/pdf").glob(
            f"attempt-*/artifacts/{document['source_id']}/*/run.json"), reverse=True)
        source = next((p.parent for p in candidates if read_json(p).get("document", {}).get("pdf_sha256") == document["pdf_sha256"]), None)
        if source is None:
            continue
        from pdf_content_benchmark.config import PreparationConfiguration
        raw = read_json(source / "run.json")
        _, pages, _, calls = recover_pages(source, raw["requested_models"][0]["catalog"],
            PreparationConfiguration.from_snapshot(raw["preparation_configuration"]))
        target = destination / document["source_id"]
        # Reject symlink escapes instead of copying outside the source run.
        for path in source.rglob("*"):
            if path.is_file() and source not in path.resolve().parents:
                raise ValueError("Recovery source contains a file outside its extraction folder")
        shutil.copytree(source, target, ignore=shutil.ignore_patterns("*.zip", "*.writing"))
        recovered[document["source_id"]] = {"seed_directory": str(target.resolve()),
            "original_directory": str(source), "pdf_sha256": document["pdf_sha256"],
            "source_run_sha256": digest((source / "run.json").read_bytes()),
            "reused_page_numbers": sorted(pages), "saved_model_response_count": len(calls),
            "missing_page_numbers": sorted(set(range(1, document["total_pdf_pages"] + 1)) - set(pages))}
    return {"parent_run": str(parent), "documents": recovered}


def recover_pages(directory, entry, config):
    """Replay complete schema-valid responses, including those not checkpointed."""
    from pdf_content_benchmark.runner import ground_page
    directory = Path(directory)
    run = read_json(directory / "run.json")
    if run["schema"]["sha256"] != content_digest(schema_snapshot()):
        raise ValueError("Saved extraction schema differs; cannot reuse page responses")
    manifests = {m["pdf_page_number"]: m for m in run["input_manifest"]}
    pages, ledgers, calls = {}, {}, []
    for number, manifest in manifests.items():
        if manifest.get("local_native_page") is not None:
            pages[number] = PageExtraction.model_validate(manifest["local_native_page"]).model_dump(mode="json")
    for path in sorted((directory / "calls").rglob("*.json")):
        call = read_json(path)
        if call.get("status") != "succeeded" or not call.get("schema_valid") or call.get("schema_name") != "PageExtraction":
            continue
        if call.get("case_id") != entry["case_id"] or call.get("model_id_requested") != entry["model_id"]:
            raise ValueError("Saved extraction response uses a different model/case")
        response = PageExtraction.model_validate(call["parsed_response"])
        number = response.pdf_page_number
        if call.get("page_ids") != [f"P{number:05d}"] or number not in manifests:
            raise ValueError("Saved response has a different assigned page")
        manifest = manifests[number]
        request_path = (directory / call["input_file"]).resolve()
        if directory.resolve() not in request_path.parents:
            raise ValueError("Saved extraction request escapes its source folder")
        request = read_json(request_path)
        original = read_json(directory / manifest["input_file"])
        if content_digest(request) != call["input_sha256"] or call["instructions_sha256"] != digest(run["prompt"]["text"].encode()):
            raise ValueError("Saved extraction request/instructions changed")
        if request["input"][-len(original["input"]):] != original["input"]:
            raise ValueError("Saved extraction request is bound to different page content")
        prepared = read_json(directory / "pdf/pages" / f"{number:05d}.json")
        if prepared["prepared_page_sha256"] != manifest["prepared_page_sha256"]:
            raise ValueError("Saved page preparation hash differs")
        ledger = {}
        pages[number] = ground_page(response, prepared, config, manifest["input_kinds"], ledger)
        ledgers[str(number)] = ledger
        calls.append((path, call))
    return run, pages, ledgers, calls


def resume_extraction(seed, *, pdf_bytes, filename, entry, parameters, pdf_configuration,
                      output_root, execution_resources, client_factory, progress, **kwargs):
    """Only missing pages use the API; efficient audit/assembly follows normally."""
    from pdf_content_benchmark import runner
    from pdf_content_benchmark.audit import audit_document
    from pdf_content_benchmark.catalog import estimate_cost
    from pdf_content_benchmark.cost_optimization import cache_parameters
    from pdf_content_benchmark.evaluation import evaluate
    from pdf_content_benchmark.parallel_pages import extract_page
    from pdf_content_benchmark.prompts import instructions
    from pdf_content_benchmark.config import PreparationConfiguration
    from pdf_content_benchmark.efficient import run_efficient
    seed = Path(seed)
    source = read_json(seed / "run.json")
    if source["document"]["pdf_sha256"] != digest(pdf_bytes):
        raise ValueError("Recovery belongs to a different original PDF")
    if source["preparation_configuration"] != pdf_configuration.snapshot():
        raise ValueError("Preparation settings changed; cannot reuse frozen page inputs")
    expected_parameters = cache_parameters(parameters, entry["model_id"], True).snapshot()
    if source["requested_models"][0]["parameters"] != expected_parameters:
        raise ValueError("Extraction settings changed; create a fresh extraction instead")
    if source["prompt"]["text"] != instructions(pdf_configuration.estimate_chart_values,
            pdf_configuration.visual_content_policy, pdf_configuration.content_rules_version):
        raise ValueError("Extraction instructions changed; cannot reuse responses")
    config = PreparationConfiguration.from_snapshot(source["preparation_configuration"])
    run, pages, ledgers, prior_calls = recover_pages(seed, entry, config)
    working = Path(output_root) / "recovered-content"
    shutil.copytree(seed, working)
    run["directory"], run["run_id"] = str(working.resolve()), working.name
    run.update(status="running", models=[])
    # Failed historical requests stay frozen in the seed. New failed-page attempts
    # must not overwrite a historical call with the same page/attempt ID.
    for path in (working / "calls").rglob("*.json"):
        if read_json(path).get("status") != "succeeded":
            path.unlink()
    model = read_json(working / "models" / f"{entry['case_id']}.json")
    model.update(status="running", calls=[], errors=[], recoveries=[])
    for path, call in prior_calls:
        copied = deepcopy(call)
        copied["reused_from"] = str(path)
        atomic_json(working / path.relative_to(seed), copied)
        model["calls"].append(copied)
    total = run["document"]["total_pdf_pages"]
    model["document"]["pages"] = [pages.get(n, runner.failed_page(n, "Awaiting resumed extraction")) for n in range(1, total + 1)]
    model["visual_policy"]["pages"] = ledgers
    manifests = {m["pdf_page_number"]: m for m in run["input_manifest"]}
    missing = sorted(set(range(1, total + 1)) - set(pages))
    run["recovery"] = {"seed_directory": str(seed), "reused_pages": sorted(pages),
        "new_extraction_pages": missing, "reused_successful_calls": len(prior_calls),
        "historical_failed_calls_excluded_from_new_charge_totals": True}
    progress({"phase": "preparation_started", "total_pages": total,
              "message": f"Reusing prepared PDF inputs and {len(pages)} saved pages; retrying {len(missing)} missing pages"})
    for n in range(1, total + 1):
        progress({"phase": "preparation", "pdf_page_number": n, "total_pages": total, "page_status": "complete", "message": f"Reused PDF preparation {n}/{total}"})
        if n in pages:
            progress({"phase": "page_finished", "case_id": entry["case_id"], "pdf_page_number": n,
                "total_pages": total, "page_status": pages[n]["status"], "message": f"Recovered saved PDF page {n}/{total}; no repeated API request"})
    def checkpoint():
        atomic_json(working / "models" / f"{entry['case_id']}.json", model)
        atomic_json(working / "run.json", {**run, "models": [model]})
    checkpoint()
    remaining, pending, stopped = iter(missing), {}, threading.Event()
    def fill():
        while len(pending) < execution_resources.page_window:
            number = next(remaining, None)
            if number is None:
                break
            prepared = read_json(working / "pdf/pages" / f"{number:05d}.json")
            future = execution_resources.extraction.submit(extract_page, prepared=prepared,
                manifest=manifests[number], run=run, entry=entry,
                parameters=cache_parameters(parameters, entry["model_id"], True), config=config,
                client_factory=client_factory, api_key="", progress=progress, stopped=stopped,
                ground_page=runner.ground_page, failed_page=runner.failed_page)
            pending[future] = number
    fill()
    while pending:
        future = next(as_completed(pending))
        number = pending.pop(future)
        item = future.result()
        model["document"]["pages"][number - 1] = item["page"]
        model["visual_policy"]["pages"][str(number)] = item["ledger"]
        for key in ("calls", "errors", "recoveries"):
            model[key].extend(item[key])
        checkpoint()
        progress({"phase": "page_finished", "case_id": entry["case_id"], "pdf_page_number": number,
            "total_pages": total, "page_status": item["page"]["status"], "message": f"Resumed PDF page {number}/{total}"})
        fill()
    all_pages = model["document"]["pages"]
    model.update(status="completed" if all(p["status"] == "complete" for p in all_pages) else "partial",
        tokens=runner.token_totals(model["calls"]), evaluation=evaluate(model["document"], None),
        source_audit=audit_document(model["document"], [read_json(working / "pdf/pages" / f"{n:05d}.json") for n in range(1, total + 1)],
                                  policy_diagnostics_by_page=model["visual_policy"]["pages"]),
        cost=estimate_cost(entry.get("pricing", {}), model["calls"], total, 0),
        coverage={"reported_complete_pages": [p["pdf_page_number"] for p in all_pages if p["status"] == "complete"],
                  "failed_or_unresolved_pages": [p["pdf_page_number"] for p in all_pages if p["status"] != "complete"]})
    run.update(models=[model], status=model["status"], completed_at=utc_now())
    atomic_json(working / "models" / f"{entry['case_id']}.json", model)
    atomic_json(working / "run.json", run)
    return run_efficient(entry=entry, parameters=parameters, pdf_configuration=config,
        execution_resources=execution_resources, client_factory=client_factory, progress=progress,
        prepared_run=run, **kwargs)
