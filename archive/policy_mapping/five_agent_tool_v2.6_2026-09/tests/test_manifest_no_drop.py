from pathlib import Path

from document_processing.manifest import (
    assert_manifest_conservation,
    detect_exact_duplicate_files,
    lock_source_manifest,
)
from schemas import DocumentState, FinalDisposition


def test_manifest_locks_every_file_and_dispositions_exact_duplicates(tmp_path: Path):
    first = tmp_path / "one.txt"
    second = tmp_path / "two.txt"
    third = tmp_path / "three.txt"
    first.write_text("same", encoding="utf-8")
    second.write_text("same", encoding="utf-8")
    third.write_text("different", encoding="utf-8")
    records = lock_source_manifest([first, second, third], country="Brazil")
    assert [item.source_id for item in records] == ["D001", "D002", "D003"]
    assert all(item.current_review_state == DocumentState.QUEUED for item in records)
    detect_exact_duplicate_files(records)
    assert records[1].final_disposition == FinalDisposition.DUPLICATE
    assert records[1].duplicate_of_source_id == "D001"
    assert records[2].final_disposition is None
    assert_manifest_conservation(records, 3)
