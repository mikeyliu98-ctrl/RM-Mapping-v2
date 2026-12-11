from policy_mapping_workflow.logbook import DurableAuditLogger, read_audit_snapshot
from policy_mapping_workflow.retention import compact_stage_inputs


def test_cleanup_keeps_stage_input_if_checksum_changed(tmp_path):
    attempt_dir = tmp_path / "stages/actions/attempt-0001"
    attempt_dir.mkdir(parents=True)
    path = attempt_dir / "input.json"
    path.write_text('{"text":"changed"}', encoding="utf-8")
    manifest = {"stages": {"actions": {"attempts": [{
        "directory": str(attempt_dir), "attempt": 1, "input_sha256": "invalid",
    }]}}}

    report = compact_stage_inputs(tmp_path, manifest)

    assert report["files_compacted"] == 0
    assert report["warnings"][0]["file"] == "stages/actions/attempt-0001/input.json"
    assert path.read_text(encoding="utf-8") == '{"text":"changed"}'
    assert list(attempt_dir.iterdir()) == [path]


def test_snapshot_can_be_read_after_a_new_event(tmp_path):
    logger = DurableAuditLogger(run_id="test", directory=tmp_path)
    logger.log_event(pipeline_stage="workflow", event_type="FIRST")
    expected = logger.snapshot()
    logger.checkpoint(journal_only=True)
    logger.log_event(pipeline_stage="workflow", event_type="LATER")

    assert read_audit_snapshot(tmp_path / "audit-snapshot.json") == expected
