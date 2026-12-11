"""History listing cannot block uploads on archived receipts or cloud files."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from policy_mapping_workflow import controller
from policy_mapping_workflow.storage import atomic_json, read_json


def test_picker_reads_only_saved_manifests_without_loading_or_mutating_runs(tmp_path, monkeypatch):
    directory = tmp_path / '2026-10-26_saved'
    saved = {'run_id': directory.name, 'country': 'Ethiopia', 'status': 'running',
             'documents': [{'large_source': 'untrusted source text'}], 'stages': {'actions': {'status': 'running'}}}
    atomic_json(directory / 'manifest.json', saved)
    before = (directory / 'manifest.json').read_bytes()
    def forbidden(*_, **__):
        pytest.fail('The picker must not load/recover workflows or read API receipts')
    monkeypatch.setattr(controller, 'load_run', forbidden)
    monkeypatch.setattr(controller, '_calls', forbidden)
    monkeypatch.setattr(controller, '_lease', forbidden)
    observed = []
    def read_only_manifest(path):
        observed.append(Path(path))
        assert Path(path).name == 'manifest.json'
        return read_json(path)
    monkeypatch.setattr(controller, 'read_json', read_only_manifest)
    rows = controller.list_runs(tmp_path)
    assert rows == [{'directory': str(directory), 'run_id': directory.name,
                     'country': 'Ethiopia', 'status': 'running'}]
    assert observed == [directory / 'manifest.json']
    assert (directory / 'manifest.json').read_bytes() == before
    assert not (directory / 'audit-snapshot.json').exists()


def test_cloud_placeholder_metadata_remains_selectable_without_a_blocking_read(tmp_path, monkeypatch):
    directory = tmp_path / 'cloud-workflow'
    atomic_json(directory / 'manifest.json', {'status': 'completed'})
    original_stat = Path.stat
    def cloud_stat(path, *args, **kwargs):
        if path == directory / 'manifest.json':
            return SimpleNamespace(st_flags=0x40000000)
        return original_stat(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'stat', cloud_stat)
    monkeypatch.setattr(controller, 'read_json', lambda *_: pytest.fail('Cloud metadata must not be hydrated by startup'))
    rows = controller.list_runs(tmp_path)
    assert rows[0]['status'] == 'not_loaded'
    assert rows[0]['metadata_unavailable'] is True
    assert rows[0]['directory'] == str(directory)


def test_damaged_history_does_not_hide_other_workflows(tmp_path):
    atomic_json(tmp_path / 'good/manifest.json', {'country': 'Ethiopia', 'status': 'completed'})
    bad = tmp_path / 'bad/manifest.json'
    bad.parent.mkdir()
    bad.write_text('{damaged')
    rows = {row['run_id']: row for row in controller.list_runs(tmp_path)}
    assert rows['good']['status'] == 'completed'
    assert rows['bad']['status'] == 'unavailable'
