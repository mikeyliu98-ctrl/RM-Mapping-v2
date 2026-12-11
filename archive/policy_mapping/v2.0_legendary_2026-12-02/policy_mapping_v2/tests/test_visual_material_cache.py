"""Visual proof parsing is reusable; current source bytes are always checked."""
import gzip
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from policy_mapping_v2.evidence import table_routing, visual_reuse
from policy_mapping_v2.workflow.storage import read_json, saved_path


@pytest.fixture
def proof_fixture(tmp_path):
    spec = importlib.util.spec_from_file_location('visual_material_fixture',
        Path(__file__).with_name('test_table_repairs_context.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    factory, runtime, candidate, logger = module.factory_and_runtime(tmp_path)
    with table_routing._MATERIAL_CACHE_LOCK:
        table_routing._MATERIAL_CACHE.clear()
        table_routing._MATERIAL_CACHE_BYTES = 0
    yield factory, runtime, candidate, logger
    factory.close()


def test_no_saved_receipts_are_scanned_when_no_visual_work_is_needed():
    cache = SimpleNamespace(visual_entries=lambda:pytest.fail('No visual request needs restoration'))
    factory = SimpleNamespace(_frozen_responses=cache)
    runtime = SimpleNamespace(snapshot=SimpleNamespace(units=[]))
    assert visual_reuse.restore_visual_sources(factory, runtime, [], None) == 0


def test_restore_stops_scanning_after_last_needed_candidate(proof_fixture, monkeypatch, tmp_path):
    factory, runtime, candidate, logger = proof_fixture
    table_routing.verify_visual_sources(factory, runtime, [candidate], logger, page_ids={'D001-P00005'})
    entries = factory._frozen_responses.visual_entries()
    assert len(entries) == 1
    runtime.unit_lookup['D001-P00005'].metadata['visual_evidence_proofs'] = '[]'
    monkeypatch.setattr(factory._frozen_responses, 'visual_entries', lambda:[
        *entries, (tmp_path/'must-not-be-read.md', entries[0][1])])
    assert visual_reuse.restore_visual_sources(factory, runtime, [candidate], logger) == 1
    assert table_routing.visual_proof(candidate, runtime.unit_lookup) is True


def test_shared_receipt_and_request_are_parsed_once_for_multiple_candidates(proof_fixture, monkeypatch):
    factory, runtime, first, logger = proof_fixture
    second = SimpleNamespace(candidate_id='T2', source_unit_ids=first.source_unit_ids,
                             evidence_quote='Farm sites | 50 | 80')
    second.model_dump = lambda **kwargs:{**first.model_dump(), 'candidate_id':'T2',
                                        'evidence_quote':second.evidence_quote}
    client = factory.client_factory(None, None, None)
    original = client.responses.create
    def create(**kwargs):
        response = original(**kwargs)
        output = json.loads(response.output_text)
        output['decisions'].append({**output['decisions'][0], 'candidate_id':'T2'})
        response.output_text = json.dumps(output)
        return response
    client.responses.create = create
    factory.client_factory = lambda *args:client
    table_routing.verify_visual_sources(factory, runtime, [first, second], logger, page_ids={'D001-P00005'})
    calls = []
    decode = table_routing._decode_visual_material
    def counted(path, raw, kind):
        calls.append(kind)
        return decode(path, raw, kind)
    monkeypatch.setattr(table_routing, '_decode_visual_material', counted)
    for candidate in (first, second, first, second):
        assert table_routing.visual_proof(candidate, runtime.unit_lookup) is True
    assert calls == ['call', 'request']
    # Cached structures contain small source bindings and hashes, not page pixels.
    cached = json.dumps([entry[0] for entry in table_routing._MATERIAL_CACHE.values()])
    assert 'image_url' not in cached and 'data:image/' not in cached


@pytest.mark.parametrize('asset', ['call', 'request', 'image', 'header'])
def test_same_size_same_mtime_byte_replacement_invalidates_cached_proof(proof_fixture, asset):
    factory, runtime, candidate, logger = proof_fixture
    table_routing.verify_visual_sources(factory, runtime, [candidate], logger, page_ids={'D001-P00005'})
    assert table_routing.visual_proof(candidate, runtime.unit_lookup) is True
    proof = json.loads(runtime.unit_lookup['D001-P00005'].metadata['visual_evidence_proofs'])[0]
    call_path = saved_path(Path(proof['receipt']['call_file']))
    if asset == 'call':
        path, before, after = call_path, b'succeeded', b'cancelled'
    elif asset == 'request':
        record = read_json(call_path)
        path = saved_path(call_path.parent.parent / record['input_file'])
        before, after = b'Nursery', b'Forgery'
    elif asset == 'image':
        path, before, after = runtime.unit_lookup['D001-P00005'].image_path, b'primary', b'changed'
    else:
        path, before, after = runtime.unit_lookup['D001-P00003'].image_path, b'header', b'forged'
    stat = path.stat()
    raw = path.read_bytes()
    data = gzip.decompress(raw) if path.suffix == '.gz' else raw
    assert before in data and len(before) == len(after)
    changed = data.replace(before, after)
    if path.suffix == '.gz':
        changed = gzip.compress(changed, compresslevel=9, mtime=0)
        # Gzip permits zero padding; keep byte length and file times unchanged
        # while the decoded request content is deliberately different.
        assert len(changed) <= len(raw)
        changed += b'\x00' * (len(raw)-len(changed))
    path.write_bytes(changed)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert path.stat().st_size == stat.st_size and path.stat().st_mtime_ns == stat.st_mtime_ns
    assert table_routing.visual_proof(candidate, runtime.unit_lookup) is False


def test_current_candidate_fields_still_bind_cached_receipt(proof_fixture):
    factory, runtime, candidate, logger = proof_fixture
    table_routing.verify_visual_sources(factory, runtime, [candidate], logger, page_ids={'D001-P00005'})
    assert table_routing.visual_proof(candidate, runtime.unit_lookup) is True
    candidate.evidence_quote = 'Nursery sites | 200 | 999'
    assert table_routing.visual_proof(candidate, runtime.unit_lookup) is False


def test_material_cache_is_bounded_and_does_not_retain_source_pixels(proof_fixture, monkeypatch):
    factory, runtime, candidate, logger = proof_fixture
    table_routing.verify_visual_sources(factory, runtime, [candidate], logger, page_ids={'D001-P00005'})
    monkeypatch.setattr(table_routing, '_MATERIAL_CACHE_ENTRIES', 1)
    assert table_routing.visual_proof(candidate, runtime.unit_lookup) is True
    assert len(table_routing._MATERIAL_CACHE) <= 1
    assert table_routing._MATERIAL_CACHE_BYTES <= table_routing._MATERIAL_CACHE_LIMIT
