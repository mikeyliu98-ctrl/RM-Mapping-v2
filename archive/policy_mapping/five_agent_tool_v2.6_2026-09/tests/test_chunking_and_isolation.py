import json

from document_processing.chunking import build_chunks, split_chunk
from document_processing.payloads import build_chunk_input
from document_processing.readers import DocumentUnit


def test_primary_units_are_covered_exactly_once():
    units = [
        DocumentUnit(
            unit_id=f"D001-P{i:03d}",
            locator=f"PDF p. {i}",
            text=("text " * 900),
            page_number=i,
        )
        for i in range(1, 10)
    ]
    chunks = build_chunks("D001", units)
    assert [uid for chunk in chunks for uid in chunk.primary_unit_ids] == [u.unit_id for u in units]
    assert len(set(uid for chunk in chunks for uid in chunk.primary_unit_ids)) == len(units)


def test_chunk_payload_contains_one_source_only():
    units = [
        DocumentUnit(unit_id="D001-P001", locator="PDF p. 1", text="Government shall establish a system.", page_number=1),
        DocumentUnit(unit_id="D001-P002", locator="PDF p. 2", text="The target is 20 percent by 2030.", page_number=2),
    ]
    chunk = build_chunks("D001", units)[0]
    request = build_chunk_input(chunk=chunk, task_text="extract")
    payload = json.loads(request[0]["content"][1]["text"])
    assert payload["document_isolation"]["source_id"] == "D001"
    rendered = json.dumps(payload)
    assert "D002" not in rendered
    assert "Government shall establish" in rendered


def test_split_children_have_disjoint_primary_units():
    units = [
        DocumentUnit(unit_id=f"D001-P{i:03d}", locator=f"PDF p. {i}", text="x" * 100, page_number=i)
        for i in range(1, 5)
    ]
    chunk = build_chunks("D001", units)[0]
    left, right = split_chunk(chunk)
    assert set(left.primary_unit_ids).isdisjoint(right.primary_unit_ids)
    assert left.primary_unit_ids + right.primary_unit_ids == chunk.primary_unit_ids
