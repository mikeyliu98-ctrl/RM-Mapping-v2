"""Source-bound policy screening recovery; historical calls are never recharged."""

from copy import deepcopy
from pathlib import Path
import shutil

from .logbook import iter_journal
from .storage import atomic_json, digest, read_json, utc_now


class AnalysisReuseUnavailable(ValueError):
    """No compatible completed analysis exists; screening can still resume."""


def freeze_policy_recovery(parent, destination, documents, settings, *, reuse_completed_analysis=False, restart_omission=False):
    from .controller import CONTINUABLE, _previous_outputs
    parent, destination = Path(parent).resolve(), Path(destination)
    previous_manifest = read_json(parent / "manifest.json")
    original = read_json(parent / "configuration.json")
    for key in ("profile", "agents", "table_reader"):
        if settings[key] != original["settings"][key]:
            raise ValueError(f"Cannot reuse policy screening after changing {key}")
    previous = _previous_outputs(parent, previous_manifest)
    by_id = {doc["source_id"]: doc for doc in documents}
    result = {"version": "policy-screening-recovery-v1", "parent_run": str(parent),
              "parent_configuration_sha256": previous_manifest["configuration_sha256"],
              "stages": {}, "focused_page_image_ids": [], "historical_new_charges": False,
              "input_upgrade": "Original PDF page images added for unresolved policy screening only"}
    # Keep source-image preparation identical in later continuations even after
    # those pages have completed screening, so matching/audit requests can replay.
    unresolved = set((original.get('policy_recovery') or {}).get('focused_page_image_ids', []))
    for stage in ("actions", "targets"):
        state = previous_manifest["stages"][stage]
        if state["status"] not in CONTINUABLE or stage not in previous:
            continue
        output = previous[stage]
        if {row["source_id"] for row in output["documents"]} != set(by_id):
            raise ValueError("Policy checkpoint source inventory differs")
        for row in output["documents"]:
            doc, record = by_id[row["source_id"]], row["runtime"]["record"]
            if record["authoritative_pdf_sha256"] != doc["pdf_sha256"]:
                raise ValueError("Policy checkpoint belongs to a different PDF")
            native = "\n\f\n".join(unit["text"] for unit in doc["units"])
            if digest(native.encode()) != record["normalized_text_sha256"]:
                raise ValueError("Policy checkpoint belongs to different extracted text")
            expected = [unit["unit_id"] for unit in doc["units"]]
            if row["expected_page_ids"] != expected or not set(row["processed_page_ids"]).issubset(expected):
                raise ValueError("Policy checkpoint page ownership differs")
            unresolved.update(set(expected) - set(row["processed_page_ids"]))
        checkpoint = destination / "stages" / f"{stage}.json"
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(state["output_path"], checkpoint)
        result["stages"][stage] = {"checkpoint": str(checkpoint.resolve()),
            "sha256": digest(checkpoint.read_bytes()), "status": state["status"],
            "source_output": state["output_path"], "source_output_sha256": state["output_sha256"]}
    if reuse_completed_analysis is not False:
        try:
            result['analysis_reuse'] = _freeze_completed_analysis(parent, destination, by_id, settings, result['stages'],
                restart_omission=restart_omission)
        except AnalysisReuseUnavailable as exc:
            if reuse_completed_analysis is True:
                raise
            result['analysis_reuse_skipped'] = str(exc)
    for _ in iter_journal(parent / "logbook.jsonl"):
        pass
    inherited = parent / 'inputs/policy-recovery'
    if (parent / 'audit-payloads').is_dir():
        shutil.copytree(parent / 'audit-payloads', destination / 'parent-audit-payloads')
    if inherited.is_dir():
        shutil.copytree(inherited, destination / 'inherited')
    # The hash-chained journal and full request/response receipts are the history.
    # Workbook/snapshot views repeat that history and can be regenerated; copying
    # their embedded historical images needlessly duplicates hundreds of MB.
    result['parent_derived_log_views'] = [str(parent/name) for name in ('logbook.xlsx', 'audit-snapshot.json')
        if (parent/name).is_file()]
    for name in ("manifest.json", "configuration.json", "logbook.jsonl"):
        source = parent / name
        if source.is_file():
            shutil.copyfile(source, destination / ("parent-" + name))
    receipts = 0
    for path in (parent / "calls").glob("*.json"):
        call = read_json(path)
        if call.get("stage") == "pdf":
            continue
        source = (parent / call["input_file"]).resolve()
        if parent not in source.parents or digest(read_json(source)) != call["input_sha256"]:
            raise ValueError("Historical policy request changed")
        for source, target in ((path, destination / "calls" / path.name),
                               (source, destination / call["input_file"])):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        receipts += 1
    result.update(focused_page_image_ids=sorted(unresolved), historical_policy_calls=receipts)
    from .screening_recovery import recover_screening
    repairs = []
    for stage in ('actions', 'targets'):
        seed = result['stages'].get(stage)
        if not seed or seed['status'] != 'partial':
            continue
        checkpoint = Path(seed['checkpoint'])
        repaired, recovered = recover_screening(stage, read_json(checkpoint), destination,
            settings, previous_manifest['profile_sha256'] if 'profile_sha256' in previous_manifest
            else original['profile_sha256'])
        if recovered:
            atomic_json(checkpoint, repaired)
            seed.update(sha256=digest(checkpoint.read_bytes()), derived_screening_recovery=recovered,
                status='partial' if repaired['summary']['partial'] else
                    ('completed_with_warnings' if repaired['partial'] else 'completed'))
            repairs.extend(recovered)
    if repairs:
        for stage in ('evidence', 'mapping'):
            result['stages'].pop(stage, None)
        result.pop('analysis_reuse', None)
        result['analysis_reuse_skipped'] = 'Recovered screening content must traverse evidence and mapping again.'
        result['screening_response_repairs'] = repairs
        # Only genuinely unresolved pages need an original-image screening retry.
        remaining = set()
        for seed in result['stages'].values():
            for row in read_json(seed['checkpoint']).get('documents', []):
                remaining.update(set(row.get('expected_page_ids', [])) - set(row.get('processed_page_ids', [])))
        result['focused_page_image_ids'] = sorted(remaining | set(
            (original.get('policy_recovery') or {}).get('focused_page_image_ids', [])))
    atomic_json(destination.parent / "policy-recovery.json", result)
    return result


def _freeze_completed_analysis(parent, destination, documents, settings, seeds, *, restart_omission=False):
    """Reuse completed evidence and, when available, its completed mapping."""
    from .controller import SUCCESS, _previous_outputs, _verify_frozen, _is_locked
    from .bridge import load_extraction, load_mapping
    current, seen = Path(parent).resolve(), set()
    while current not in seen and len(seen) < 16:
        seen.add(current)
        manifest = read_json(current/'manifest.json')
        frozen = read_json(current/'configuration.json')
        if manifest['stages']['evidence']['status'] in SUCCESS:
            available = ['evidence'] + (['mapping'] if manifest['stages']['mapping']['status'] in SUCCESS else [])
            if current != parent and _is_locked(current):
                raise ValueError('Analytical checkpoint ancestor is still running')
            _verify_frozen(current, manifest, check_code=False)
            for key in ('profile', 'agents', 'table_reader', 'include_images'):
                if settings[key] != frozen['settings'][key]:
                    raise AnalysisReuseUnavailable(f'Cannot reuse analytical checkpoints after changing {key}')
            for stage in ('actions', 'targets'):
                if (stage not in seeds or manifest['stages'][stage].get('output_sha256') !=
                        seeds[stage]['source_output_sha256']):
                    raise AnalysisReuseUnavailable('Analytical checkpoint screening inputs differ')
            previous = _previous_outputs(current, manifest)
            from .omission_checkpoints import bound_omission_checkpoints
            bound = {} if restart_omission else bound_omission_checkpoints(current, documents)
            relocations = []
            resume = {}
            for stage in available:
                output = deepcopy(previous[stage])
                if {row['source_id'] for row in output['documents']} != set(documents):
                    raise ValueError('Analytical checkpoint source inventory differs')
                for row in output['documents']:
                    if row['status'] != 'complete':
                        raise ValueError('Only complete analytical checkpoints can be reused')
                    if stage == 'mapping' and row['source_id'] in bound:
                        saved = bound[row['source_id']]
                        row['mapping'] = deepcopy(saved['data']['mapping'])
                        target = destination/'omission'/f"{row['source_id']}.json"
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(saved['path'], target)
                        resume[row['source_id']] = {key: saved['data'][key] for key in
                            ('pass_number', 'omission_audits', 'chunk_audit')}
                        if 'page_scopes' in saved['data']:
                            resume[row['source_id']]['page_scopes'] = saved['data']['page_scopes']
                        resume[row['source_id']].update(checkpoint=str(target.resolve()), sha256=saved['sha256'])
                    extraction = row['extraction'] if stage == 'evidence' else row['mapping']['extraction']
                    (load_extraction(extraction) if stage == 'evidence' else load_mapping(row['mapping']))
                    runtime, doc = extraction['runtime'], documents[row['source_id']]
                    record = runtime['record']
                    expected = [unit['unit_id'] for unit in doc['units']]
                    native = '\n\f\n'.join(unit['text'] for unit in doc['units'])
                    if (record['authoritative_pdf_sha256'] != doc['pdf_sha256'] or
                            record['normalized_text_sha256'] != digest(native.encode()) or
                            [unit['unit_id'] for unit in runtime['units']] != expected or
                            record['expected_page_ids'] != expected):
                        raise ValueError('Analytical checkpoint PDF, text or page ownership differs')
                    runtime['source_path'] = doc['content_path']
                    runtime['authoritative_pdf_path'] = doc.get('source_pdf_path') or doc['content_path']
                    for unit in runtime['units']:
                        if not unit.get('image_path'):
                            continue
                        image = Path(unit['image_path']).resolve()
                        actual = digest(image.read_bytes())
                        try:
                            frozen_hash = manifest['frozen_files'].get(str(image.relative_to(current)))
                        except ValueError:
                            frozen_hash = None
                        # PDF-upload workflows import assets after the initial
                        # run freeze; their hashes belong to the verified import
                        # checkpoint rather than manifest.frozen_files.
                        try:
                            imported_hash = previous.get('import', {}).get('artifact_hashes', {}).get(
                                str(image.relative_to(current)))
                        except ValueError:
                            imported_hash = None
                        expected_hash = (unit['metadata'].get('table_image_sha256') or
                            unit['metadata'].get('policy_image_sha256') or frozen_hash or imported_hash)
                        # Optional blank-page renders were derived after the
                        # original input freeze. Verify their pixels against a
                        # fresh render of the hash-verified original PDF.
                        receipt_path = image.with_suffix('.json')
                        if not expected_hash and receipt_path.is_file() and doc.get('source_pdf_path'):
                            receipt = read_json(receipt_path)
                            expected = {'source_pdf_sha256': doc['pdf_sha256'],
                                'pdf_page_number': unit['page_number'], 'max_dpi': 144,
                                'max_dimension_pixels': 2400, 'image_sha256': actual}
                            if all(receipt.get(k) == v for k, v in expected.items()):
                                import pymupdf as fitz
                                pdf_path = Path(doc['source_pdf_path'])
                                if digest(pdf_path.read_bytes()) != doc['pdf_sha256']:
                                    raise ValueError('Original PDF changed before analytical image verification')
                                with fitz.open(pdf_path) as pdf:
                                    page = pdf[unit['page_number'] - 1]
                                    scale = min(2.0, 2400 / max(page.rect.width, page.rect.height))
                                    expected_hash = digest(page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).tobytes('png'))
                        if not expected_hash or actual != expected_hash:
                            raise ValueError('Analytical checkpoint source image is unbound or changed')
                        target = destination/'analysis-assets'/f'{actual}{image.suffix.lower()}'
                        target.parent.mkdir(parents=True, exist_ok=True)
                        if not target.exists():
                            shutil.copyfile(image, target)
                        if digest(target.read_bytes()) != actual:
                            raise ValueError('Source image changed while freezing analytical recovery')
                        unit['image_path'] = str(target.resolve())
                        relocations.append({'source': str(image), 'frozen': str(target.resolve()), 'sha256': actual})
                checkpoint = destination/'stages'/f'{stage}.json'
                atomic_json(checkpoint, output)
                state = manifest['stages'][stage]
                seeds[stage] = {'checkpoint': str(checkpoint.resolve()), 'sha256': digest(checkpoint.read_bytes()),
                    'status': state['status'], 'source_run': str(current), 'source_output': state['output_path'],
                    'source_output_sha256': state['output_sha256'],
                    'asset_relocations_only': not (stage == 'mapping' and bool(resume)),
                    'derived_from_omission_checkpoint': stage == 'mapping' and bool(resume)}
            return {'source_run': str(current), 'stages': available,
                'source_configuration_sha256': manifest['configuration_sha256'], 'asset_relocations': relocations,
                'omission_resume': resume}
        ancestor = (frozen.get('policy_recovery') or {}).get('parent_run')
        if not ancestor:
            break
        current = Path(ancestor).resolve()
    raise AnalysisReuseUnavailable('No complete, compatible evidence/mapping pair exists in this recovery lineage')


def seed_policy_checkpoints(directory, manifest, recovery, logger):
    for stage, item in recovery["stages"].items():
        source = Path(item["checkpoint"])
        if digest(source.read_bytes()) != item["sha256"]:
            raise ValueError("Frozen policy screening seed changed")
        stage_dir = Path(directory) / "stages" / stage / "attempt-0001"
        stage_dir.mkdir(parents=True, exist_ok=True)
        target = stage_dir / "output.json"
        shutil.copyfile(source, target)
        attempt = {"attempt": 1, "directory": str(stage_dir), "status": item["status"],
                   "completed_at": utc_now(), "duration_seconds": 0,
                   "output_sha256": item["sha256"], "reused_from": deepcopy(item),
                   "new_api_calls": 0, "summary": read_json(target).get("summary", {})}
        atomic_json(stage_dir / "attempt.json", attempt)
        manifest["stages"][stage].update(status=item["status"], current_attempt=1,
            output_path=str(target), output_sha256=item["sha256"], attempts=[attempt])
    logger.log_event(pipeline_stage="workflow", event_type="POLICY_CHECKPOINTS_REUSED", status="RECORDED",
        summary=f"Retained {len(recovery['stages'])} source-verified policy checkpoints; remaining checks can resume.",
        payload=recovery)
