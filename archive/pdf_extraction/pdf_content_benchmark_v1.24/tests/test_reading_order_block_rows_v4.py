"""A TOC row can be an exact whole heading/paragraph, never a guessed pair."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.reading_order import audit_reading_order, split_cross_column_blocks
from pdf_content_benchmark.storage import digest
from .conftest import block
from .test_reading_order_structured_v4 import toc_fixture, toc_proof


def block_rows(version=4, kind="heading"):
    prep, output = toc_fixture(version)
    listing = output["blocks"][1]
    output["blocks"] = output["blocks"][:1]+[
        block(text,block_id=f"ROW-{i}",order=i+1,block_type=kind,
            source_region_ids=[f"H{i}"]+([f"W{i}"] if i<5 else [])+[f"P{i}"])
        for i,text in enumerate(listing["list_items"])]
    return prep,output


@pytest.mark.parametrize("kind",["heading","paragraph"])
def test_exact_whole_row_encoding_proves_all28_occurrences_without_rewriting(kind):
    prep,output = block_rows(kind=kind)
    before = deepcopy((prep,output))
    result = audit_reading_order(output,prep)
    assert not result["flags"] and result["matched_source_line_occurrences"] == result["expected_source_line_occurrences"] == 28
    proof = toc_proof(result)
    assert proof["check"] == "measured_block_row_associations" and proof["proved"]
    assert proof["one_row_per_authoritative_block"] and proof["no_cross_block_pairs"]
    assert len(proof["rows"]) == 11 and all(row["whole_authoritative_block_matched"] for row in proof["rows"])
    assert {row["output_block_type"] for row in proof["rows"]} == {kind}
    assert result["version"] == "source-line-reading-order-v4.2"
    copied,ledger = split_cross_column_blocks(output,prep)
    assert copied == output and not ledger["transformed"]
    assert (prep,output) == before and not result["fidelity_certified"]


def test_source_whitespace_can_vary_but_original_response_is_preserved():
    prep,output = block_rows()
    output["blocks"][1]["text"] = "\t"+output["blocks"][1]["text"].replace(" "," \n ")+"  "
    before = deepcopy(output)
    assert not audit_reading_order(output,prep)["flags"]
    assert output == before


@pytest.mark.parametrize("mutation",["page_label_destination","paragraph_destination","swapped_numbers",
    "reordered_rows","missing_row","missing_continuation","duplicate_row","duplicate_unclaimed_row",
    "merged_rows","extra_em_dash","extra_prefix_punctuation","extra_suffix_punctuation",
    "changed_case","wrong_block_type","contradictory_items","extra_authoritative_block"])
def test_row_block_proof_never_accepts_missing_repeated_or_repaired_source_pairs(mutation):
    prep,output = block_rows()
    first,second = output["blocks"][1:3]
    if mutation in {"page_label_destination","paragraph_destination"}:
        first["text"],number = first["text"].rsplit(" ",1)
        added = block(number,block_id="DESTINATION",block_type="page_label" if mutation.startswith("page_label") else "paragraph",
            source_region_ids=["P0"])
        output["blocks"].insert(2,added)
        for i,value in enumerate(output["blocks"]): value["reading_order"] = i
    elif mutation == "swapped_numbers":
        first["text"],second["text"] = first["text"][:-2]+"21",second["text"][:-2]+"20"
    elif mutation == "reordered_rows":
        first["reading_order"],second["reading_order"] = second["reading_order"],first["reading_order"]
    elif mutation == "missing_row":
        output["blocks"].pop(1)
    elif mutation == "missing_continuation":
        first["text"] = first["text"].replace("Alpha source continuation ","")
    elif mutation in {"duplicate_row","duplicate_unclaimed_row"}:
        duplicate = deepcopy(first)
        duplicate.update(block_id="DUPLICATE",reading_order=100)
        if mutation == "duplicate_unclaimed_row": duplicate["source_region_ids"] = []
        output["blocks"].append(duplicate)
    elif mutation == "merged_rows":
        first["text"] += "\n"+second["text"]
        first["source_region_ids"] += second["source_region_ids"]
        output["blocks"].pop(2)
    elif mutation == "extra_em_dash":
        first["text"] = first["text"][:-2]+"— 20"
    elif mutation == "extra_prefix_punctuation":
        first["text"] = "• "+first["text"]
    elif mutation == "extra_suffix_punctuation":
        first["text"] += "."
    elif mutation == "changed_case":
        first["text"] = first["text"].replace("Alpha","alpha")
    elif mutation == "wrong_block_type":
        first["block_type"] = "page_label"
    elif mutation == "contradictory_items":
        first["list_items"] = ["A different source row 20"]
    else:
        output["blocks"].insert(2,block("Invented content",block_id="EXTRA"))
        for i,value in enumerate(output["blocks"]): value["reading_order"] = i
    before = deepcopy((prep,output))
    result = audit_reading_order(output,prep)
    assert result["requires_review"] and {"reading_order_structure_unresolved","reading_order_alignment_incomplete"}&set(result["flags"])
    assert (prep,output) == before


@pytest.mark.parametrize("version",[1,2,3])
def test_block_encoding_does_not_enable_a_new_legacy_proof(version):
    prep,output = block_rows(version)
    result = audit_reading_order(output,prep)
    assert result["flags"] == ["reading_order_structure_unresolved"]
    assert result["version"] == "source-line-reading-order-v3" and "structured_source_checks" not in result


CANARY = Path(__file__).resolve().parents[1]/"validation/improvements_2026_10_20/vector-group-canary/2026-10-20_12-14-34_gpt-6-luna_655d90"


def saved_page5():
    if not (CANARY/"workflow.json").exists():
        pytest.skip("Immutable local source-row canary unavailable")
    workflow = json.loads((CANARY/"workflow.json").read_text())
    prepared = json.loads((CANARY/"pdf/pages/00005.json").read_text())
    candidates = {case:next(page for page in workflow["candidates"][case]["pages"] if page["pdf_page_number"]==5)
        for case in ("C0001","C0002","V0002")}
    return prepared,candidates


def test_actual_page5_corrected_exact_rows_pass_but_raw_split_labels_and_added_dashes_do_not():
    prep,candidates = saved_page5()
    files = [CANARY/"workflow.json",CANARY/"pdf/pages/00005.json",CANARY/"source.pdf"]
    before_hashes = {path:digest(path.read_bytes()) for path in files}
    before = deepcopy((prep,candidates))
    corrected = audit_reading_order(candidates["V0002"],prep)
    assert corrected["flags"] == [] and corrected["matched_source_line_occurrences"] == corrected["expected_source_line_occurrences"] == 28
    proof = toc_proof(corrected)
    assert proof["proved"] and len(proof["rows"]) == 11 and proof["one_row_per_authoritative_block"]
    assert {row["output_block_type"] for row in proof["rows"]} == {"heading"}
    for case in ("C0001","C0002"):
        result = audit_reading_order(candidates[case],prep)
        assert "reading_order_structure_unresolved" in result["flags"]
        assert not toc_proof(result)["proved"]
    assert (prep,candidates) == before
    assert all(digest(path.read_bytes()) == hashed for path,hashed in before_hashes.items())


@pytest.mark.parametrize("version",[1,2,3])
def test_legacy_results_match_frozen_prechange_module_byte_for_byte(version):
    snapshots = list(CANARY.glob("**/reading_order.py"))
    snapshots += list((Path(__file__).resolve().parents[1]/"outputs/2026-10-20_sentence_scope_source-v3/code-snapshot/pdf_content_benchmark").glob("reading_order.py"))
    if not snapshots:
        pytest.skip("Frozen prechange source implementation unavailable")
    original = next((path for path in snapshots if 'source-line-reading-order-v4"' in path.read_text()),None)
    if original is None:
        pytest.skip("Prechange v4 implementation unavailable")
    spec = importlib.util.spec_from_file_location("pdf_content_benchmark._reading_order_frozen_previous",original)
    previous = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(previous)
    fixtures = [toc_fixture(version),block_rows(version),block_rows(version,"paragraph")]
    source,candidates = saved_page5()
    source["content_rules_version"] = version
    fixtures.extend((source,value) for value in candidates.values())
    for prep,output in fixtures:
        old = previous.audit_reading_order(deepcopy(output),deepcopy(prep))
        current = audit_reading_order(output,prep)
        assert json.dumps(current,ensure_ascii=False,separators=(",",":")) == json.dumps(old,ensure_ascii=False,separators=(",",":"))
        old_split = previous.split_cross_column_blocks(deepcopy(output),deepcopy(prep))
        current_split = split_cross_column_blocks(output,prep)
        assert json.dumps(current_split,ensure_ascii=False,separators=(",",":")) == json.dumps(old_split,ensure_ascii=False,separators=(",",":"))


def test_original_list_row_proof_matches_the_frozen_prechange_proof_exactly():
    path = Path(__file__).resolve().parents[1]/"outputs/2026-10-20_sentence_scope_source-v3/code-snapshot/pdf_content_benchmark/reading_order.py"
    if not path.exists():
        pytest.skip("Frozen prechange source implementation unavailable")
    spec = importlib.util.spec_from_file_location("pdf_content_benchmark._reading_order_frozen_list_previous",path)
    previous = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(previous)
    prep,output = toc_fixture()
    old = previous.audit_reading_order(deepcopy(output),deepcopy(prep))
    current = audit_reading_order(output,prep)
    assert current["flags"] == old["flags"] == []
    assert current["structured_source_checks"] == old["structured_source_checks"]
