"""Bounded views of independently sourced duties for Roadmap comparison."""

import re

from policy_mapping_v2.core.deterministic_validator import original_evidence_part, validate_candidate_source
from policy_mapping_v2.core.schemas import ErrorCode

from policy_mapping_v2.evidence.legislative_context import EXPLANATORY, PROPOSED_BILL
from policy_mapping_v2.evidence.prose_evidence import unique_source_span
from policy_mapping_v2.evidence.table_routing import tables, visual_proof


VERSION = 'linked-provisions-v2'
_SECTION = re.compile(r'(?m)^[ \t]*(\d{1,3})\.\s*(?=\(\d{1,2}\)|[A-Z])')
_SUBSECTION = re.compile(r'(?m)^[ \t]*(?:\d{1,3}\.\s*)?\((\d{1,2})\)')
_PARAGRAPH = re.compile(r'(?m)^[ \t]*\([a-z]\)')


def _compact(value):
    return re.sub(r'[^a-z]', '', value.casefold())


def _role(text):
    if ('livestockbreeding' in text and 'registered' in text and 'validlicen' in text):
        return 'registration_and_licence'
    if all(word in text for word in ('livestockbreeder', 'file', 'returns', 'pedigree', 'performance')):
        return 'breeding_returns'
    if ('approvedanimalfeedstuff' in text and 'container' in text and 'label' in text):
        return 'approved_feed_label'
    if ('declaretheanimalfeedstufftobeanapprovedanimalfeed' in text and 'requirements' in text
            and 'assignaserialnumber' in text):
        return 'feed_approval_conditions'
    if ('approvedanimalfeedstuff' in text and 'standardsorspecifications' in text
            and all(word in text for word in ('import', 'manufactur', 'sell'))):
        return 'feed_market_controls'
    if (re.search(r'produce.{0,30}(?:efficacious|effective).{0,35}veterinaryvaccines', text)
            or all(word in text for word in ('manufactur', 'market', 'distribut', 'veterinaryvaccines'))):
        return 'veterinary_vaccine_supply'
    if ('livestock' in text and 'coordination' in text and 'nationalandcount' in text):
        return 'cross_level_livestock_coordination'
    if 'publicparticipat' in text and 'governance' in text:
        return 'public_participation'
    if ('coordinateandplan' in text and 'eradicationprogrammes' in text and 'county' in text
            and any(word in text for word in ('tsetse', 'animaldisease', 'livestockdisease'))
            and not any(word in text for word in ('technicalservices', 'surveillance', 'quarantine'))):
        return 'animal_disease_programme_governance'
    if ('information' in text
            and (('important' in text and re.search(r'publishandpublici[sz]e', text))
                 or ('anyperson' in text and 'request' in text and 'board' in text))):
        return 'sector_information_access'
    if ('hiveproducts' in text and all(part in text for part in ('regulat', 'process', 'sale', 'import'))):
        return 'livestock_product_standards'
    if ('technicalservices' in text and 'eradicationprogrammes' in text and 'farmers' in text):
        return 'producer_animal_health_delivery'
    if ('leather' in text and any(term in text for term in ('industrialparks', 'smallandmediumenterprises',
            'technologyincubation', 'technologiesthroughincubation', 'inputstomanufacturers'))
            or 'livestockexportprocessingzones' in text and 'coldstorage' in text):
        return 'specialized_value_chain_support'
    if 'steriliz' in text and 'animalcarcass' in text and 'animalfeedstuff' in text:
        return 'regulated_feed_safety_control'
    if ('breedingactivities' in text and 'intellectualproperty' in text and 'own' in text
            or 'creatorofbreeds' in text and 'custodian' in text):
        return 'producer_rights'
    if re.search(r'designandconstructionof(?:livestock|animal)structures', text):
        if 'setstandardsforlivestockinfrastructure' in text:
            return 'infrastructure_standards'
        if 'monitorcompliancewithstandards' in text and 'withinthecounty' in text:
            return 'infrastructure_compliance'
    if 'designatelaboratoriesforrespectivetests' in text:
        return 'designate_testing_labs'
    if all(word in text for word in ('designatedlaboratory', 'analyse', 'certificateofanalysis', 'sample')):
        return 'testing_certificate'
    if (re.search(r'directstrategic(?:livestock)?researchandpolicy', text)
            and re.search(r'prioriti[sz]e(?:the)?researchagenda', text)):
        return 'research_policy_priorities'
    return None


def _locked_clause(quote, text):
    exact = unique_source_span(quote, text)
    if not exact:
        return ''
    start = text.index(exact)
    sections = list(_SECTION.finditer(text, 0, start + len(exact)))
    # A competing section number within the evidence makes the scope ambiguous.
    if not sections or sections[-1].start() > start + 3:
        return ''
    section = sections[-1]
    local = list(_SUBSECTION.finditer(text, section.start(), start + len(exact)))
    if any(marker.start() > start + 3 for marker in local):
        return ''
    return section[1] + (f'({local[-1][1]})' if local else '')


def linked_provisions(runtime, candidates, contexts):
    """Compare complementary duties without copying their claims into the candidate."""
    if getattr(runtime.record, 'legal_status', '') != PROPOSED_BILL:
        return contexts
    checksum = runtime.record.authoritative_pdf_sha256
    grouped = {}
    for candidate in candidates:
        # These statutory control hints do not establish a quantitative commitment.
        if not hasattr(candidate, 'policy_action') or candidate.source_id != runtime.record.source_id:
            continue
        quote = original_evidence_part(candidate.evidence_quote)
        role = _role(_compact(quote))
        if not role or len(candidate.source_unit_ids) != 1:
            continue
        unit = runtime.unit_lookup.get(candidate.source_unit_ids[0])
        if (unit is None or unit.unreadable or tables(unit.metadata) or '|' in quote
                or unit.metadata.get('legislative_page_role') == EXPLANATORY
                or unit.metadata.get('pdf_sha256') != checksum):
            continue
        errors = validate_candidate_source(candidate, runtime.unit_lookup)
        if errors and (errors != [ErrorCode.NON_VERBATIM_QUOTE]
                       or visual_proof(candidate, runtime.unit_lookup, prose_only=True) is not True):
            continue
        context = contexts.get(candidate.candidate_id) or {}
        if context and (context.get('source_pdf_sha256') != checksum or context.get('page_id') != unit.unit_id):
            continue
        clause = context.get('clause') or _locked_clause(quote, unit.text)
        grouped.setdefault(role, []).append((candidate, unit, quote, clause, context))

    def excerpt(unit, quote):
        return {'page_id': unit.unit_id, 'pdf_page': unit.page_number, 'text': quote}

    result = dict(contexts)
    def add(entry, kind, code, excerpts):
        candidate, unit, quote, clause, context = entry
        hint = {'kind': kind, 'comparison_action_numbers': [code], 'excerpts': excerpts,
                'role': 'independently_sourced_related_duties_for_comparison_only'}
        # Exact locked text may anchor a related duty when the native OCR was
        # corrupt. This package supplies no independent locator-repair proof.
        if not context:
            context = {'kind': 'legislative_clause', 'activity': candidate.evidence_quote,
                       'clause': clause, 'context_only': True, 'page_id': unit.unit_id,
                       'evidence_page_ids': list(candidate.source_unit_ids),
                       'source_pdf_sha256': checksum, 'legal_status': runtime.record.legal_status}
        result[candidate.candidate_id] = {**context,
            'operative_mechanisms': [*context.get('operative_mechanisms', []), hint],
            'comparison_action_numbers': sorted({*context.get('comparison_action_numbers', []), code})}

    for licence in grouped.get('registration_and_licence', []):
        for returns in grouped.get('breeding_returns', []):
            if (licence[1].unit_id != returns[1].unit_id or not licence[3] or not returns[3]
                    or licence[3].split('(')[0] != returns[3].split('(')[0]):
                continue
            excerpts = [excerpt(item[1], item[2]) for item in (licence, returns)]
            for item in (licence, returns):
                add(item, 'linked_licensing_and_compliance', '1J', excerpts)
            break

    for designation in grouped.get('designate_testing_labs', []):
        for certificate in grouped.get('testing_certificate', []):
            if (designation[1].unit_id != certificate[1].unit_id or not designation[3] or not certificate[3]
                    or designation[3].split('(')[0] != certificate[3].split('(')[0]):
                continue
            for item in (designation, certificate):
                add(item, 'linked_compliance_testing', '1J',
                    [excerpt(peer[1], peer[2]) for peer in (designation, certificate)])
            break

    for compliance in grouped.get('infrastructure_compliance', []):
        # The matched object permits a comparison of separately owned duties.
        # It does not assert a legal cross-reference between the two sections.
        for standards in grouped.get('infrastructure_standards', []):
            if compliance[3] and standards[3] and abs(compliance[1].page_number - standards[1].page_number) <= 4:
                add(compliance, 'linked_infrastructure_standards', '1J', [excerpt(standards[1], standards[2])])
                break

    for label in grouped.get('approved_feed_label', []):
        related = [excerpt(peer[1], peer[2]) for role in ('feed_approval_conditions', 'feed_market_controls')
                   for peer in grouped.get(role, []) if label[3] and peer[3]
                   and 0 <= label[1].page_number - peer[1].page_number <= 1]
        if related:
            add(label, 'linked_approved_feed_controls', '1J', related[:3])

    for role, code in (('veterinary_vaccine_supply', '1C'), ('cross_level_livestock_coordination', '9O'),
                       ('public_participation', '9O'), ('producer_rights', '9O'),
                       ('animal_disease_programme_governance', '1J'), ('sector_information_access', '0L'),
                       ('livestock_product_standards', '1J'), ('producer_animal_health_delivery', '1C'),
                       ('specialized_value_chain_support', '1J'), ('regulated_feed_safety_control', '1J')):
        for item in grouped.get(role, []):
            if item[3]:
                add(item, role, code, [excerpt(item[1], item[2])])

    for priority in grouped.get('research_policy_priorities', []):
        for original in priority[4].get('related_provision', {}).get('excerpts', []):
            if original['page_id'] != priority[1].unit_id:
                continue
            markers = list(_PARAGRAPH.finditer(original['text']))
            for marker, following in zip(markers, markers[1:]):
                span = original['text'][marker.start():following.start()].strip()
                words = _compact(original['text'][marker.end():following.start()])
                if (len(span) <= 500 and words.startswith('advise') and 'policy' in words
                        and 'research' in words and ('cabinetsecretary' in words or 'minister' in words)):
                    add(priority, 'linked_science_policy_mandate', '9N', [{**original, 'text': span}])
                    break
    return result
