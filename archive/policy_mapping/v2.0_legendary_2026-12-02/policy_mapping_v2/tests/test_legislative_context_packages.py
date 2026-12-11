import json
from types import SimpleNamespace

import pymupdf
import pytest

from policy_mapping_v2.evidence import legislative_context as lc
from policy_mapping_v2.workflow.storage import file_digest


class Logger:
    def __init__(self):
        self.events = []

    def log_event(self, **event):
        self.events.append(event)


def runtime(tmp_path, texts, *, name='bill.pdf', sidebar=False):
    path = tmp_path / name
    with pymupdf.open() as pdf:
        for n, text in enumerate(texts):
            p = pdf.new_page(width=600, height=800)
            p.insert_textbox(pymupdf.Rect(30, 50, 415 if sidebar else 570, 750), text, fontsize=10)
            if sidebar and n == 1:
                p.insert_textbox(pymupdf.Rect(440, 55, 570, 100), 'Offences relating\nto unrelated livestock', fontsize=9)
        pdf.save(path)
    units = [SimpleNamespace(unit_id=f'D001-P{i+1:05d}', locator=f'PDF p. {i+1}',
                             page_number=i+1, text=text, metadata={}) for i, text in enumerate(texts)]
    return SimpleNamespace(snapshot=SimpleNamespace(authoritative_pdf_path=path, units=units,
            total_pdf_pages=len(units)), record=SimpleNamespace(source_id='D001',
            authoritative_pdf_sha256=file_digest(path), legal_status=lc.PROPOSED_BILL),
            unit_lookup={u.unit_id:u for u in units})


def candidate(quote, pages, *, identity='A1', source_id='D001'):
    return SimpleNamespace(candidate_id=identity, evidence_quote=quote, source_id=source_id,
                           source_unit_ids=[f'D001-P{n:05d}' for n in pages], page_or_section='PDF p. 3; §53(d)')


def test_continuing_institution_gets_source_bound_mandate_and_labeled_siblings(tmp_path):
    rt = runtime(tmp_path, [
        'AN ACT of Parliament\n1. The guiding principles of this Act are to maintain livestock biodiversity.\n'
        '2. In this Act,\nCentre means the National Animal Genetic Centre established under section 40;',
        'PART VII - THE NATIONAL ANIMAL GENETIC CENTRE\n'
        '40. There is established the National Animal Genetic Centre.\n'
        '41. The functions of the Centre shall be to -\n(a) conserve animal genetic resources;\n'
        '(b) establish and manage an animal genetic resources gene bank;',
        '(c) produce and distribute germplasm;\n(d) serve as a reference laboratory for genotyping and testing semen.\n'
        '42. The board may acquire assets.',
        'MEMORANDUM OF OBJECTS AND REASONS\n42. The Centre operates a laboratory.'])
    c = candidate('serve as a reference laboratory for genotyping and testing semen.', [3])
    log = Logger();lc.bind_clause_context(rt, [c], log)
    bound = lc.clause_contexts(rt, [c])['A1']
    assert bound['clause'] == '41(d)' and bound['governing_page_id'] == 'D001-P00002'
    assert bound['context_version'] == lc.CONTEXT_VERSION
    assert [z['page_id'] for z in bound['related_provision']['excerpts']] == ['D001-P00002','D001-P00003']
    related = json.dumps(bound['related_provision'])
    assert 'conserve animal genetic resources' in related and 'gene bank' in related
    assert 'not_automatic_outcomes' in bound['related_provision']['role']
    assert 'livestock biodiversity' in json.dumps(bound['controlling_provisions'])
    assert bound['institution_heading']['page_id'] == 'D001-P00002'
    assert 'National Animal Genetic Centre' in json.dumps(bound['institution_provisions'])
    assert bound['locator_verification']['method'] == 'native_exact_quote'
    assert bound['locator_verification']['clause'] == '41(d)'
    assert 'MEMORANDUM' not in json.dumps(bound)
    assert log.events[0]['payload'] == bound
    lc.append_clause_locators(rt, [c])
    assert c.page_or_section == 'PDF p. 3; §41(d)'


def test_multisource_quote_and_subsection_continuation_exclude_marginal_heading(tmp_path):
    rt = runtime(tmp_path, [
        'AN ACT of Parliament\n9. A person may apply.',
        '10. (1) The Minister may make regulations for better breeding.\n'
        '(2) Despite the generality of subsection (1), the',
        'Minister may make regulations prescribing -\n(a) pedigree and performance testing of livestock;\n'
        '(b) genetic evaluation;\n11. Other provisions apply.'], sidebar=True)
    c = candidate('the Minister may make regulations prescribing -\n(a) pedigree and performance testing of livestock;', [2,3])
    lc.bind_clause_context(rt, [c], Logger())
    bound = lc.clause_contexts(rt, [c])['A1']
    assert bound['clause'] == '10(2)' and bound['evidence_page_ids'] == c.source_unit_ids
    assert 'Minister may make regulations' in bound['governing_text']
    assert 'Offences relating' not in bound['governing_text']
    assert 'Offences relating' not in json.dumps(bound['related_provision'])
    lc.append_clause_locators(rt, [c])
    assert c.page_or_section == 'PDF p. 2; PDF p. 3; §10(2)'


def test_continuing_letters_do_not_turn_ocr_one_into_a_new_subsection(tmp_path):
    rt = runtime(tmp_path, [
        'AN ACT of Parliament\n99. (1) The Cabinet Secretary may prescribe rules.\n'
        '(2) The county authority may make regulations providing for-\n(a) rural markets;',
        '(k) fishery cooperatives;\n(1) powers and duties of inspectors;\n'
        '(m) inspection charges;\n(n) matters for regional market planning;\n'
        '(o) mechanisms for coordination between national and county governments;',
    ])
    c = candidate('mechanisms for coordination between national and county governments;', [2])
    lc.bind_clause_context(rt, [c], Logger())
    context = lc.clause_contexts(rt, [c])['A1']
    assert context['clause'] == '99(2)(o)'
    assert context['governing_page_id'] == 'D001-P00001'
    assert context['governing_text'] == '(2) The county authority may make regulations providing for-'


def test_genetic_lab_mechanism_links_only_its_own_institutional_mandate(tmp_path):
    rt = runtime(tmp_path, [
        'AN ACT of Parliament\n'
        'PART VII - THE ANIMAL GENETIC RESOURCES CENTRE\n'
        '51. There is established the Animal Genetic Resources Centre.\n'
        '52. The functions of the Centre shall be to -\n'
        '(a) provide for the conservation of animal genetic resources;\n'
        '(b) establish a gene bank;\n',
        '(c) serve as a reference laboratory for genotyping and semen evaluation.\n'
        '53. The board may acquire or sell office equipment.',
    ])
    lab = candidate('serve as a reference laboratory for genotyping and semen evaluation.', [2])
    administration = candidate('The board may acquire or sell office equipment.', [2], identity='A2')
    lc.bind_clause_context(rt, [lab, administration], Logger())
    bound = lc.clause_contexts(rt, [lab, administration])
    assert bound['A1']['clause'] == '52(c)'
    assert bound['A1']['comparison_action_numbers'] == ['1A']
    proof = bound['A1']['operative_mechanisms'][0]['excerpts'][0]
    assert proof['pdf_page'] == 1 and 'conservation of animal genetic resources' in proof['text']
    assert 'operative_mechanisms' not in bound['A2']


def test_manufacturing_licence_requires_conditions_in_its_own_section(tmp_path):
    rt = runtime(tmp_path, [
        'AN ACT of Parliament\n'
        '93. (1) No person shall manufacture any animal feedstuff except under a licence.\n',
        '(2) Where the application meets the requirements, issue the applicant a licence to '
        'manufacture animal feedstuff.\n'
        '94. (1) A person may apply for a licence to manufacture any animal feed for export.',
    ])
    regulated = candidate('No person shall manufacture any animal feedstuff except under a licence.', [1])
    separate = candidate('A person may apply for a licence to manufacture any animal feed for export.', [2], identity='A2')
    lc.bind_clause_context(rt, [regulated, separate], Logger())
    bound = lc.clause_contexts(rt, [regulated, separate])
    hint = bound['A1']['operative_mechanisms'][0]
    assert hint['comparison_action_numbers'] == ['1J']
    assert hint['excerpts'][0]['pdf_page'] == 2
    assert hint['excerpts'][1]['pdf_page'] == 1
    assert 'application meets the requirements' in hint['excerpts'][0]['text']
    assert 'operative_mechanisms' not in bound['A2']
    lc.bind_clause_context(rt, [regulated], Logger(), mechanism_review=False)
    legacy = lc.clause_contexts(rt, [regulated])['A1']
    assert legacy['context_version'] == 2
    assert legacy['interpretation_instructions'] == lc.LEGACY_CONTEXT_INSTRUCTIONS
    assert 'operative_mechanisms' not in legacy


def test_locked_training_clause_can_get_context_without_verifying_its_locator(tmp_path):
    standards = ('82. (1) The Cabinet Secretary may make regulations prescribing standards '
                 'for the establishment of livestock farmers training centres.')
    county = ('(2) A County Executive Committee Member responsible for livestock may establish '
              'a livestock farmers training centre in accordance with the standards developed in accordance '
              'with subsection (1).')
    native = 'AN ACT of Parliament\n' + standards + '\n' + county.replace('Executive', 'VExecutiye')
    rt = runtime(tmp_path, [native])
    unit = rt.snapshot.units[0]
    unit.text = native.replace('VExecutiye', 'Executive')
    unit.metadata.update(pdf_sha256=rt.record.authoritative_pdf_sha256,
                         authoritative_pdf_page='1', content_page_sha256='saved-page-digest')
    statute = candidate(standards, [1])
    power = candidate(county, [1], identity='A2')
    lc.bind_clause_context(rt, [statute, power], Logger())
    bound = lc.clause_contexts(rt, [statute, power])
    assert bound['A1']['locator_verification']['method'] == 'native_exact_quote'
    assert bound['A2']['related_clause'] == '82(2)' and bound['A2']['context_only']
    assert 'locator_verification' not in bound['A2']
    assert 'clause' not in bound['A2']
    assert bound['A2']['comparison_action_numbers'] == ['1J']
    assert len(bound['A2']['operative_mechanisms'][0]['excerpts']) == 2
    before = (power.page_or_section, power.source_unit_ids[:], power.evidence_quote)
    lc.append_clause_locators(rt, [power])
    assert (power.page_or_section, power.source_unit_ids, power.evidence_quote) == before
    assert lc.duplicate_rank(rt, statute) > lc.duplicate_rank(rt, power)
    power.evidence_quote = county.replace('(2)', '(3)', 1)
    unit.text = unit.text.replace(county, power.evidence_quote, 1)
    lc.bind_clause_context(rt, [power], Logger())
    assert not lc.clause_contexts(rt, [power])


def test_explanatory_summary_and_other_source_never_become_operative_context(tmp_path):
    rt = runtime(tmp_path, ['AN ACT of Parliament\n10. The Authority shall regulate livestock inputs.',
        'MEMORANDUM OF OBJECTS AND REASONS\n11. The Authority shall regulate livestock inputs.'])
    memo = candidate('The Authority shall regulate livestock inputs.', [2])
    other = candidate('The Authority shall regulate livestock inputs.', [1], identity='A2', source_id='D002')
    lc.bind_clause_context(rt, [memo,other], Logger())
    assert not lc.clause_contexts(rt, [memo,other])
    assert rt.snapshot.units[1].metadata['legislative_page_role'] == lc.EXPLANATORY


def test_pdf_cache_reuses_text_but_rechecks_source_bytes_and_page_inventory(tmp_path, monkeypatch):
    rt = runtime(tmp_path, ['AN ACT of Parliament\n10. The Authority shall regulate livestock inputs.'])
    lc._read_pdf.cache_clear()
    calls = 0; real_open = pymupdf.open
    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_open(*args, **kwargs)
    monkeypatch.setattr(pymupdf, 'open', counted)
    assert lc._native_pages(rt) == lc._native_pages(rt)
    assert calls == 1
    rt.snapshot.total_pdf_pages = 2
    with pytest.raises(ValueError, match='page inventory'):
        lc._native_pages(rt)
    rt.snapshot.total_pdf_pages = 1
    rt.snapshot.authoritative_pdf_path.write_bytes(b'changed source')
    with pytest.raises(ValueError, match='Original PDF changed'):
        lc._native_pages(rt)


def test_raw_and_body_binding_validate_the_source_once(tmp_path, monkeypatch):
    rt = runtime(tmp_path, ['AN ACT of Parliament\n10. The Authority shall regulate livestock inputs.'])
    c = candidate('The Authority shall regulate livestock inputs.', [1])
    checks = []

    def checked(path):
        checks.append(path)
        return file_digest(path)

    monkeypatch.setattr(lc, 'file_digest', checked)
    lc.bind_clause_context(rt, [c], Logger())
    assert lc.clause_contexts(rt, [c])['A1']['clause'] == '10'
    assert checks == [rt.snapshot.authoritative_pdf_path]
    rt.snapshot.authoritative_pdf_path.write_bytes(b'changed source')
    with pytest.raises(ValueError, match='Original PDF changed'):
        lc.bind_clause_context(rt, [c], Logger())
    assert checks == [rt.snapshot.authoritative_pdf_path] * 2


def test_context_cannot_cross_document_or_quote_ownership_when_reading_cached_binding(tmp_path):
    rt = runtime(tmp_path, ['AN ACT of Parliament\n10. The Authority shall regulate livestock inputs.'])
    c = candidate('The Authority shall regulate livestock inputs.', [1])
    lc.bind_clause_context(rt, [c], Logger())
    assert lc.clause_contexts(rt, [c])
    c.source_id = 'D002'
    assert not lc.clause_contexts(rt, [c])
    c.source_id = 'D001';c.evidence_quote = 'This changed quote is unsupported by any source.'
    assert not lc.clause_contexts(rt, [c])


def test_long_context_is_not_silently_erased_and_drafts_are_not_legal_bindings(tmp_path):
    preamble = '10. The Authority, ' + 'acting under the stated livestock framework, '*20 + 'shall provide services to -\n'
    rt = runtime(tmp_path, ['AN ACT of Parliament\n'+preamble+'(a) regulate livestock inputs and products.\n11. Another provision.'])
    c = candidate('regulate livestock inputs and products.', [1])
    lc.bind_clause_context(rt, [c], Logger())
    bound = lc.clause_contexts(rt, [c])['A1']
    assert len(bound['governing_text']) > 480
    assert 'shall provide services' in bound['governing_text']
    rt.record.legal_status = lc.DRAFT_POLICY
    rt.snapshot.units[0].metadata.clear()
    lc.bind_clause_context(rt, [c], Logger())
    assert not lc.clause_contexts(rt, [c])
