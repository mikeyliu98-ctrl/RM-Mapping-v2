from types import SimpleNamespace

from policy_mapping_v2.core.deterministic_validator import validate_candidate_source
from policy_mapping_v2.core.schemas import ErrorCode, PolicyActionCandidate, PolicyTargetCandidate

from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL, clause_contexts
from policy_mapping_v2.evidence.legislative_repairs import (
    _continuation_span,
    _locator_signature,
    _ocr_evidence,
    _ocr_quote,
    _store_locator_context,
    _typographic_span,
    repair_legislative_quotes,
    retain_verified_locator_repairs,
    split_bound_actions,
)


def test_continuation_accepts_only_the_original_two_page_passage():
    first = ("(1) The Cabinet Secretary may, in consultation with the Authority, make regulations "
             "for the better carrying out of the provisions on breeding.\n"
             "(2) Despite the generality of subsection (1), the Cabinet Secretary may make regulations prescribing—")
    second = "(a) pedigree certification and performance testing for animals marketed through the designated channel."
    quote = first.replace("(2) Despite", "Despite") + "\n" + second
    assert _continuation_span(quote, [first, second]) == first + "\n" + second
    assert _continuation_span(quote.replace("subsection (1)", "subsection (3)"), [first, second]) is None
    assert _continuation_span(quote.replace("testing for", "testing is not required for"), [first, second]) is None
    assert _continuation_span(quote, [second, first]) is None


def test_native_typography_repair_refuses_moved_decimal_or_ambiguous_text():
    native = "Maintain a verified data base of 17.7 tonnes of material."
    quote = native.replace("data base", "data báse")
    assert _typographic_span(quote, native) == native
    assert _typographic_span(quote, native.replace("17.7", "177")) is None
    assert _typographic_span(quote, native + "\n" + native) is None


def test_small_ocr_repair_preserves_modals_and_numbers():
    native = ("In appointing members of the board under this section, the appointing authority shall observe "
              "the principles of gender and regional balance and have due regard to the principle of equal "
              "opportunities for persons with disabilities, including when making appointments for a period of 12 months.")
    assert _ocr_quote(native.replace("regard", "rep rd"), native) == native
    assert _ocr_quote(native.replace("shall", "shall not"), native) is None
    assert _ocr_quote(native.replace("12 months", "13 months"), native) is None


def _fixture(quote, *, page_ids=("D001-P00002",)):
    lookup = {f'D001-P{number:05d}': SimpleNamespace(unit_id=f'D001-P{number:05d}', page_number=number,
        locator=f'PDF p. {number}', text=quote if number == 2 else 'Unrelated original text.',
        metadata={}, layout_sensitive=False, unreadable=False) for number in range(1, 3)}
    action = PolicyActionCandidate(candidate_id="D001-A00001", source_id="D001", origin_chunk_id="C1",
        source_unit_ids=list(page_ids), page_or_section="PDF p. 2", domain="Livestock", instrument_type="Regulation",
        evidence_quote=quote, policy_action="Registration and genetic evaluation.", atomic_measure="Genetic evaluation.")
    runtime = SimpleNamespace(unit_lookup=lookup, record=SimpleNamespace(source_id="D001",
        legal_status=PROPOSED_BILL, authoritative_pdf_sha256="source-checksum"))
    captured = []
    logger = SimpleNamespace(log_event=lambda **event: captured.append(event), log_candidate_transition=lambda **event: captured.append(event))
    return SimpleNamespace(runtime=runtime, actions=[action], action_origin_pages={"C1": set(page_ids)},
                           next_action_sequence=2), logger, captured


def test_breeding_split_uses_only_the_verified_owned_page():
    quote = "approve stud identification, register breeding animals and undertake performance recording and genetic evaluation;"
    extraction, logger, events = _fixture(quote)
    split_bound_actions(extraction, logger, [quote, "Unrelated text."])
    assert [action.candidate_id for action in extraction.actions] == ["D001-A00001"]
    split_bound_actions(extraction, logger, ["Unrelated text.", quote])
    assert [action.evidence_quote for action in extraction.actions] == [
        "approve stud identification, register breeding animals", "undertake performance recording and genetic evaluation"]
    assert all(action.source_unit_ids == ["D001-P00002"] for action in extraction.actions)
    assert not any(validate_candidate_source(action, extraction.runtime.unit_lookup) for action in extraction.actions)
    assert events[-1]['payload']['parent']['candidate_id'] == 'D001-A00001'


def test_local_ocr_must_confirm_the_entire_owned_parent_before_splitting():
    quote = "approve stud identification, register breeding animals and undertake performance recording and genetic evaluation;"
    extraction, logger, events = _fixture(quote)
    bodies = ["Unrelated text.", "Hidden OCR: undertake performance recording and genetic evaluation;"]
    pages = []

    def mismatch(page):
        pages.append(page)
        return quote.replace("register breeding animals", "never register breeding animals")

    split_bound_actions(extraction, logger, bodies, mismatch)
    assert [action.candidate_id for action in extraction.actions] == ["D001-A00001"]
    assert pages == [2]
    split_bound_actions(extraction, logger, bodies, lambda page: quote if page == 2 else "")
    assert len(extraction.actions) == 2
    assert events[-1]['payload']['source_method'] == 'local source-image OCR'


def test_lettered_ocr_repairs_target_text_without_changing_its_quantity_or_scope():
    quote = '(r) provide forage on registered land for 17.7 hectares by 2030;'
    native = quote.replace(' on ', ' dh ')
    fixture, logger, _ = _fixture(native)
    unit = fixture.runtime.unit_lookup['D001-P00002']
    target = PolicyTargetCandidate(candidate_id='D001-T00001', source_id='D001', origin_chunk_id='C1',
        source_unit_ids=[unit.unit_id], page_or_section=unit.locator, domain='Livestock',
        target_description='Forage coverage on registered land', target='Cover 17.7 hectares',
        target_numeric_value=17.7, units='hectares', by_when='2030',
        atomic_measure='Forage coverage on registered land', evidence_quote=quote)
    before = target.model_dump()
    args = (fixture.runtime, [target], fixture.action_origin_pages, logger)
    for wrong in (quote.replace('17.7', '177'), quote.replace('2030', '2036')):
        assert repair_legislative_quotes(*args, bodies=['', native], read_image=lambda _: wrong) == set()
    assert repair_legislative_quotes(*args, bodies=['', native],
                                     read_image=lambda _: quote) == {target.candidate_id}
    assert target.model_dump() == before
    assert validate_candidate_source(target, fixture.runtime.unit_lookup) == []
    assert fixture.runtime.unit_lookup['D001-P00001'].text == 'Unrelated original text.'


def test_continuation_measures_never_become_evidence_for_preceding_page():
    lead = ("(1) The Cabinet Secretary may, in consultation with the Authority, make regulations for the better "
            "carrying out of the provisions relating to breeding.\n(2) Despite subsection (1), the Cabinet "
            "Secretary may make regulations prescribing—")
    body = ("(a) pedigree, performance testing and estimation of breeding value;\n"
            "(b) mechanisms for improved breeding;\n"
            "(c) identification and multiplication of breeding material;\n"
            "(d) genetic evaluation;\n"
            "(e) maintaining the national register of pedigree breeders.")
    extraction, logger, _ = _fixture(lead + "\n" + body, page_ids=("D001-P00001", "D001-P00002"))
    units = extraction.runtime.unit_lookup
    units["D001-P00001"].text = lead
    units["D001-P00002"].text = "Poor hidden OCR extraction on this page."
    split_bound_actions(extraction, logger, [lead, body])
    assert len(extraction.actions) == 2
    assert all(action.source_unit_ids == ["D001-P00002"] for action in extraction.actions)
    assert units["D001-P00001"].text == lead
    action = extraction.actions[0].model_copy(update={"source_unit_ids": ["D001-P00001"], "page_or_section": "PDF p. 1"})
    assert validate_candidate_source(action, units) == [ErrorCode.NON_VERBATIM_QUOTE]
    assert not validate_candidate_source(extraction.actions[0], units)


def test_locator_receipt_survives_context_refresh_only_for_same_quote_and_citation():
    extraction, _, _ = _fixture("Maintain a strategic vaccines reserve for the country.")
    runtime, action = extraction.runtime, extraction.actions[0]
    unit = runtime.unit_lookup[action.source_unit_ids[0]]
    proof = {"status": "verified", "method": "source_image_rapidocr", "candidate_sha256": _locator_signature(action),
             "source_pdf_sha256": "source-checksum", "evidence_page_ids": action.source_unit_ids,
             "governing_page_id": "D001-P00001"}
    row = {"activity": action.evidence_quote, "page_id": unit.unit_id, "source_pdf_sha256": "source-checksum",
           "clause": "41(e)", "locator_verification": proof}
    _store_locator_context(unit, action.candidate_id, row)
    retain_verified_locator_repairs(runtime, [action], unit.metadata.clear)
    assert clause_contexts(runtime, [action])[action.candidate_id] == row
    action.page_or_section += "; §41(f)"
    retain_verified_locator_repairs(runtime, [action], unit.metadata.clear)
    assert not clause_contexts(runtime, [action])


def test_ocr_locator_keeps_mechanism_from_preceding_actual_institution_heading():
    quote = "(e) maintain a strategic vaccines reserve for the country;"
    extraction, logger, _ = _fixture(quote)
    runtime, action = extraction.runtime, extraction.actions[0]
    runtime.snapshot = SimpleNamespace(units=list(runtime.unit_lookup.values()))
    runtime.record.normalized_text_sha256 = "locked-text-checksum"
    action.page_or_section = "PDF p. 2; §40(4)(e)"
    screening = {"runtime": {"record": vars(runtime.record)}, "outputs": [{"output": {"actions": [
        {"page_or_section": "Section 41", "source_unit_ids": ["D001-P00002"]}]}}]}
    original_pages = ["AN ACT of Parliament\nPART IV - VETERINARY VACCINES INSTITUTE\n"
                      "40. The Institute applies its board rules.", quote + "\nPART V - UNRELATED AUTHORITY"]
    ocr_pages = ["PART IV - VETERINARY VACCINES INSTITUTE\n41. The functions of the Institute shall be to -",
                 original_pages[1]]
    _ocr_evidence(runtime, [action], screening, logger, lambda page: ocr_pages[page - 1], original_pages)
    assert action.page_or_section == "PDF p. 2; §41(e)"
    unit = runtime.unit_lookup[action.source_unit_ids[0]]
    retain_verified_locator_repairs(runtime, [action], unit.metadata.clear)
    context = clause_contexts(runtime, [action])[action.candidate_id]
    assert context["comparison_action_numbers"] == ["1C"]
    assert context["institution_heading"]["page_id"] == "D001-P00001"
    assert "UNRELATED" not in context["institution_heading"]["text"]
def test_letter_l_repair_preserves_real_subsection_and_source_wording():
    from policy_mapping_v2.evidence.legislative_context import _bound_paragraph

    duty = 'Establish a national livestock information and census system.'
    page = '6. (2) The authority shall do the following.\n(k) Maintain other facilities;\n(1) ' + duty + '\n(m) Ensure the facility is staffed.'
    offset, marker = _bound_paragraph(page, duty)
    assert page[offset:].startswith(duty) and marker[1] == 'l'
    unrelated = page.replace('(m)', '7. (2)')
    _, marker = _bound_paragraph(unrelated, duty)
    assert marker is None or marker[1] != 'l'

