"""Automatic best-effort delivery, independent of quality-check acceptance."""

from copy import deepcopy

from .acceptance import text_acceptance, comparison_issues
from .evidence import build_evidence_allowlist, resolve_source_evidence
from .storage import utc_now

REVIEW_GATED = "review_gated_v1"
AUTOMATIC = "automatic_best_effort_v1"
POLICIES = {REVIEW_GATED, AUTOMATIC}


def automatic(run):
    return run.get("workflow", {}).get("configuration", {}).get("delivery_policy", run.get("delivery_policy", REVIEW_GATED)) == AUTOMATIC


def finalize(run):
    """Pick available machine output without claiming that warnings passed.

    Prefer the source-bound verifier's selected candidate. If it failed, choose
    a raw candidate by usable status and native-word coverage, with stable ties.
    Block count is never a completeness score. No candidate content is rewritten.
    """
    from .two_pass import (_validate_raw_snapshot, _page, _prepared_page,
        _candidate_visual_ledger, _audit_picture_scope_consensus, audit_page)
    if not automatic(run):
        raise ValueError("Automatic delivery is not enabled for this workflow")
    _validate_raw_snapshot(run)
    state = run["workflow"]
    previous = deepcopy(state["selections"])
    assessments = {}
    supplied = {row["pdf_page_number"] for row in run["input_manifest"]}
    for number in range(1, run["document"]["total_pdf_pages"] + 1):
        key = str(number)
        selection = state["selections"].get(key, {})
        if number not in supplied:
            continue  # No source preparation: preserve a failed placeholder.
        prepared, manifest = _prepared_page(run, number)
        verifier = next((v for v in state["verifications"] if v["verification_id"] == selection.get("verification")), None)
        decision = (verifier or {}).get("decision") or {}
        evidence = resolve_source_evidence(decision.get("source_evidence", []), build_evidence_allowlist(prepared, manifest))
        verified = (decision.get("pdf_page_number") == number and decision.get("decision") in {"accept_a", "accept_b", "corrected"}
                    and evidence["status"] == "resolved")
        chosen = selection.get("candidate_id") if verified else None
        chosen_page = _page(state["candidates"][chosen], number) if chosen in state["candidates"] else None
        if chosen_page is None or chosen_page["status"] == "failed":
            options = []
            for index, candidate_id in enumerate(state["raw_case_ids"]):
                value = _page(state["candidates"][candidate_id], number)
                if value is None:
                    continue
                audit = audit_page(value, prepared, _candidate_visual_ledger(run, candidate_id, number))
                native = audit.get("native_text_agreement") or {}
                # Usable partial output wins over unreadable/failed output.
                rank = (2 if value["status"] == "failed" else 1 if value["status"] == "unreadable" else 0,
                    native.get("missing_word_occurrences", 0), index)
                options.append((rank, candidate_id, value))
            if not options:
                continue  # The assembler supplies an explicit failed placeholder.
            _, chosen, chosen_page = min(options, key=lambda item: item[0])
            verified = False
        audit = audit_page(chosen_page, prepared, _candidate_visual_ledger(run, chosen, number))
        _audit_picture_scope_consensus(run, number, prepared, audit)
        assessment = text_acceptance(chosen_page, audit,
            decision.get("remaining_uncertainties") if verified else None, source_verified=verified)
        prior = state.get("text_acceptance", {}).get(key, {})
        if prior.get("candidate_id") == chosen:
            assessment["blockers"] = list(dict.fromkeys(assessment["blockers"] + prior.get("blockers", [])))
            assessment["warnings"] = list(dict.fromkeys(assessment["warnings"] + prior.get("warnings", [])))
        if not verified:
            row = next(row for row in state["comparison"] if row["pdf_page_number"] == number)
            flags, differences = comparison_issues(row, [_page(state["candidates"][case], number) for case in state["raw_case_ids"]])
            if flags or differences:
                assessment["blockers"].append("Independent passes retain a source/text disagreement")
        assessment["ready"] = not assessment["blockers"]
        # Preserve diagnostics as diagnostics. Delivery is permitted by the user's
        # best-effort policy, not by changing quality failures to passes.
        assessments[key] = {**assessment, "candidate_id": chosen, "pdf_page_number": number}
        state["selections"][key] = {"candidate_id": chosen, "accepted": assessment["ready"],
            "verification": selection["verification"] if verified else "automatic_best_effort",
            "reason": "Automatic best-effort delivery: " + ("source-audited candidate" if verified else "available raw candidate") +
                ("; quality warnings: " + "; ".join(assessment["blockers"]) if assessment["blockers"] else "; no blocking text issue detected")}
    state["delivery_assessments"] = assessments
    if state["configuration"].get("native_text_priority", False):
        from .two_pass import apply_native_text_priority, reassess_text_completeness
        if apply_native_text_priority(run):
            reassess_text_completeness(run)
            state["delivery_assessments"] = deepcopy(state["text_acceptance"])
    state["delivery_finalized"] = True
    state.setdefault("delivery_history", []).append({"timestamp": utc_now(), "policy": AUTOMATIC,
        "previous_selections": previous, "new_api_calls": 0, "human_review_required": False})
    return run


def report(run, assembly):
    """Describe completed delivery while keeping quality acceptance independent."""
    state = run["workflow"]
    rows = []
    for page in assembly["document"]["pages"]:
        number = page["pdf_page_number"];key = str(number)
        selection = state["selections"].get(key, {})
        assessment = state.get("delivery_assessments", {}).get(key, {})
        warnings = list(assessment.get("blockers", [])) + list(assessment.get("warnings", []))
        warnings += list(page.get("uncertainty_notes", []))
        errors = [e for v in state["verifications"] if v["pdf_page_number"] == number for e in v.get("errors", [])]
        if errors:
            warnings.append("Audit errors retained; delivered available extraction")
        if not selection.get("accepted"):
            warnings.append("Quality checks did not pass; best-effort output retained")
        failed = page["status"] == "failed"
        if page["status"] == "unreadable":
            warnings.append("Source text remains unreadable")
        rows.append({"pdf_page_number": number, "candidate_id": selection.get("candidate_id"),
            "status": "failed" if failed else "delivered_with_warnings" if warnings else "delivered",
            "quality_checks_passed": bool(selection.get("accepted")),
            "warnings": list(dict.fromkeys(warnings)), "errors": errors, "human_review_required": False})
    failures = [row["pdf_page_number"] for row in rows if row["status"] == "failed"]
    warnings = [row["pdf_page_number"] for row in rows if row["warnings"]]
    return {"policy": AUTOMATIC, "status": "completed_with_failures" if failures else "completed_with_warnings" if warnings else "completed",
        "human_review_required": False, "pending_human_review_pages": [],
        "delivered_pages": [row["pdf_page_number"] for row in rows if row["status"] != "failed"],
        "failed_pages": failures, "warning_pages": warnings, "pages": rows,
        "quality_unresolved_pages": list(assembly["unresolved_pages"]), "zero_omissions_certified": False}


def create_copy(source, destination, *, native_text_priority=False):
    """Apply automatic delivery locally, preserving the original saved run."""
    from pathlib import Path
    import shutil
    from .two_pass import load_workflow, save_workflow
    from .storage import atomic_json, code_snapshot, digest
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or source in destination.parents or destination in source.parents or destination.exists():
        raise ValueError("Choose a new separate delivery directory")
    before = {str(p.relative_to(source)): digest(p.read_bytes()) for p in source.rglob("*") if p.is_file()}
    shutil.copytree(source, destination)
    run = load_workflow(destination)
    state = run["workflow"]
    candidates, verdicts = deepcopy(state["candidates"]), deepcopy(state["verifications"])
    state["configuration"]["delivery_policy"] = AUTOMATIC
    if native_text_priority:
        state["configuration"]["native_text_priority"] = True
    state["delivery_conversion_origin"] = {"source_directory": str(source), "source_workflow_sha256": before["workflow.json"],
        "created_at": utc_now(), "new_api_calls": 0, "code": code_snapshot()}
    finalize(run)
    assert all(state["candidates"][key] == value for key, value in candidates.items())
    assert state["verifications"] == verdicts
    save_workflow(run)
    root = Path(__file__).resolve().parents[1]
    for relative in state["delivery_conversion_origin"]["code"]["files"]:
        target = destination / "delivery-code" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / relative, target)
    after = {str(p.relative_to(source)): digest(p.read_bytes()) for p in source.rglob("*") if p.is_file()}
    assert before == after, "Original saved run changed"
    receipt = {"source_directory": str(source), "delivery_directory": str(destination), "new_api_calls": 0,
        "original_files_unchanged": len(before), "candidates_unchanged": state["candidates"] == candidates,
        "source_candidates_unchanged": True, "native_priority_candidates": list(state.get("native_priority_repairs", {})),
        "historical_verdicts_unchanged": True,
        "delivery": state["delivery"]}
    atomic_json(destination / "automatic-delivery-report.json", receipt)
    (destination / "README.md").write_text(
        "# Automatic best-effort PDF delivery\n\n"
        "Human review is disabled. Use `assembled.json` as the authoritative content output. "
        "Available content is delivered after bounded AI auditing, even when omissions or uncertainties remain. "
        "`assembled.md` and `workflow.xlsx` provide readable exports.\n\n"
        "`automatic-delivery-report.json` and `assembly-manifest.json` distinguish delivered pages, warnings, "
        "quality-check failures and failed-page placeholders. Delivery does not imply every quality check passed. "
        "No missing wording is invented. All original candidates, source images and AI verdicts are preserved.\n\n"
        "This is a local delivery-policy conversion with no additional API calls. Existing prompt/call records "
        "remain historical; new UI/CLI runs use the v10 automatic-delivery audit prompt.\n", encoding="utf-8")
    return receipt


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser(description="Create a separate automatic best-effort delivery from a saved workflow; no API calls")
    parser.add_argument("source")
    parser.add_argument("--output", required=True)
    parser.add_argument("--native-text-priority", action="store_true", help="Prefer reliable native PDF text over omitted AI wording")
    args = parser.parse_args()
    result = create_copy(args.source, args.output, native_text_priority=args.native_text_priority)
    print(json.dumps({"status": result["delivery"]["status"], "delivered_pages": result["delivery"]["delivered_pages"],
        "failed_pages": result["delivery"]["failed_pages"], "human_review_required": False, "new_api_calls": 0}))
