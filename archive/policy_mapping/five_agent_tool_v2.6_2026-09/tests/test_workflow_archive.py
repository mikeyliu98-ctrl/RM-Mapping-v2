import json
from zipfile import ZipFile

import pytest

from policy_mapping_workflow.archive_runs import archive_runs
from policy_mapping_workflow.file_lock import acquire_run_lock


def saved(root, name, *, parent=None):
    run = root / name
    run.mkdir(parents=True)
    (run / "manifest.json").write_text(json.dumps({"status": "failed"}))
    if parent:
        (run / "configuration.json").write_text(json.dumps({"policy_recovery": {"parent_run": str(parent)}}))
    (run / "payload.json").write_bytes(b"preserved diagnostic evidence")
    return run


def test_archives_a_complete_dependency_chain_and_restores_original_bytes(tmp_path):
    root = tmp_path / "outputs"
    parent = saved(root, "parent")
    child = saved(root, "child", parent=parent)
    archive = tmp_path / "archive.zip"

    with pytest.raises(ValueError, match="still depends"):
        archive_runs(root, archive, [parent.name])
    with acquire_run_lock(child):
        with pytest.raises(RuntimeError, match="active worker"):
            archive_runs(root, archive, [parent.name, child.name])
    assert (parent / "payload.json").is_file()

    result = archive_runs(root, archive, [parent.name, child.name])
    assert result["verified_files"] == 5
    assert not parent.exists() and not child.exists()
    with ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        assert bundle.read("parent/payload.json") == b"preserved diagnostic evidence"
        assert json.loads(bundle.read("child/configuration.json"))["policy_recovery"]["parent_run"] == str(parent)
