"""Typed, source-verified citation repairs; never edit a policy description."""
from copy import deepcopy
import re
from collections import defaultdict
from types import SimpleNamespace

from pydantic import BaseModel, ConfigDict, Field, create_model
from policy_mapping_v2.core.schemas import (
    MappingValidationDecision,
    MappingValidationOutput,
    MatchOutcome,
    ReviewDecision,
    ErrorCode,
)
from policy_mapping_v2.core.deterministic_validator import original_evidence_part
from policy_mapping_v2.workflow.storage import digest, file_digest

VERSION = 'mapping-source-correction-2'
RULES = '''Source correction protocol (overrides prose-only correction requests):
Mapping REVISE can change a linkage/alignment. If approval also depends on a
longer evidence quote or corrected citation, return source_correction with the
complete exact quote, original assigned source_unit_ids, verified source_clauses,
supports_unchanged_description=true and a reason. Preserve the action/target
description, instrument, quantities, actor and all conditions. Use the printed
subsection and lettered paragraph references, for example 44(1)(g). If the header
is on the preceding page, keep the quote and its physical page(s) exactly assigned
and include the visible paragraph markers. Do not put a
source correction only in explanation. Python must verify and apply the patch
before export. If the source cannot support the unchanged description, reject
with INCOMPLETE_EVIDENCE. Otherwise source_correction=null. Never assume that a
suggested correction has already been applied.
'''.strip()


class SourceCorrection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    evidence_quote: str = Field(min_length=5, max_length=10000)
    source_unit_ids: list[str] = Field(min_length=1)
    source_clauses: list[str] = Field(min_length=1)
    supports_unchanged_description: bool
    explanation: str = Field(min_length=5)


class SourceAwareDecision(MappingValidationDecision):
    source_correction: SourceCorrection | None = None


# Keep the public schema name, but its new schema hash records the typed field.
SourceAwareOutput = create_model('MappingValidationOutput', decisions=(list[SourceAwareDecision], ...))


def adapt_response(factory, result, context):
    """Keep typed proposals out of legacy shared decision/storage schemas."""
    candidates = {v['candidate_id']:v for v in context.get('state_before', []) if isinstance(v, dict)}
    cleaned = []
    with factory._lock:
        proposals = factory.__dict__.setdefault('_source_correction_proposals', {})
        for decision in result.decisions:
            raw = decision.model_dump(mode='json')
            patch = raw.pop('source_correction', None)
            if patch is not None:
                item = candidates.get(decision.candidate_id)
                if item is None:
                    raise ValueError('Source correction lacks its exact request candidate')
                proposals[(context.get('source_id'), decision.candidate_id)] = {
                    'candidate': deepcopy(item), 'patch':patch}
            cleaned.append(MappingValidationDecision.model_validate(raw))
    return MappingValidationOutput(decisions=cleaned)


def conditional_source_approval(explanation):
    """Routing guard for an older/prose-only answer, never evidence verification."""
    return bool(re.search(r'\b(?:revise|correct|extend|expand|replace)\s+(?:the\s+)?'
        r'(?:evidence\s+(?:span|quote)|quote|locator|citation)\b|'
        r'\bwith\s+(?:that|this|the)\s+(?:citation|quote|locator)\s+correction\b', explanation, re.I))


def _verified_quote_clauses(text, start, stop):
    """Bind each visible marker to its operative section and subsection."""
    from policy_mapping_v2.evidence.legislative_context import (
        _CLAUSE,
        _PARAGRAPH,
        _local_subsections,
        _recover_letter_l,
    )

    text = _recover_letter_l(text)
    sections = list(_CLAUSE.finditer(text))
    section = next((item for item in reversed(sections) if item.start() <= start), None)
    if section is None or any(start < item.start() < stop for item in sections):
        raise ValueError('Source correction cannot cross into an unrelated operative section')
    first = section.start()
    end = next((item.start() for item in sections if item.start() > first), len(text))
    scope = text[first:end]
    number = section[1]
    markers = sorted(
        [(first + marker.start(), 'subsection', marker[1])
            for marker in _local_subsections(scope, len(scope))] +
        [(first + marker.start(), 'paragraph', marker[1]) for marker in _PARAGRAPH.finditer(scope)])
    # A parent citation may be proved by a governing marker on an earlier
    # page. A newly cited local paragraph must occur inside the exact quote.
    supported = defaultdict(set, {number: {number}})
    subsection = number
    local = None
    entered = False

    def remember():
        supported[subsection].add(subsection)
        if local:
            supported[local[0]].add(local[1])
            supported[local[1]].add(local[1])

    for position, kind, label in markers:
        if position >= stop:
            break
        if not entered and position >= start:
            if position > start:
                remember()
            entered = True
        if kind == 'subsection':
            subsection = f'{number}({label})'
            local = None
        else:
            local = (f'{number}({label})', f'{subsection}({label})')
        if entered:
            remember()
    if not entered:
        remember()
    return number, {code: next(iter(values)) for code, values in supported.items() if len(values) == 1}


def verify_patch(candidate, patch, runtime):
    """Native-PDF proof only; image-derived changes require their own audit."""
    from policy_mapping_v2.evidence.prose_evidence import unique_source_interval, unique_source_span
    from policy_mapping_v2.evidence.table_routing import canonical_prose_clause
    import pymupdf
    if not patch.supports_unchanged_description or patch.source_unit_ids != candidate.source_unit_ids:
        raise ValueError('Source repair cannot change the measure or assigned physical pages')
    if not unique_source_span(original_evidence_part(candidate.evidence_quote), patch.evidence_quote):
        raise ValueError('Source repair must retain the complete original evidence')
    path = runtime.snapshot.authoritative_pdf_path
    if file_digest(path) != runtime.record.authoritative_pdf_sha256:
        raise ValueError('Original PDF changed before source correction')
    units = [runtime.unit_lookup[p] for p in candidate.source_unit_ids]
    if any(u.metadata.get('table_image_primary') or u.layout_sensitive for u in units):
        raise ValueError('Image/table source corrections require independent visual verification')
    if any(b.page_number != a.page_number + 1 for a, b in zip(units, units[1:])):
        raise ValueError('Corrected prose must belong to consecutive original PDF pages')
    with pymupdf.open(path) as pdf:
        native = '\n'.join(pdf[u.page_number-1].get_text() for u in units)
        context = pdf[units[0].page_number-2].get_text() + '\n' if units[0].page_number > 1 else ''
    matched = unique_source_interval(patch.evidence_quote, native)
    if not matched:
        raise ValueError('Corrected quote is not one exact span on the original assigned PDF pages')
    exact = native[matched[0]:matched[1]]
    begin = len(context) + matched[0]
    section, supported = _verified_quote_clauses(context + native, begin, begin + len(exact))
    proposed = [canonical_prose_clause(clause) for clause in patch.source_clauses]
    if not proposed or None in proposed or len(set(proposed)) != len(proposed):
        raise ValueError('Source correction requires unique explicit clause references')
    old = [canonical_prose_clause(clause) for clause in re.findall(r'§\s*([^;]+)', candidate.page_or_section)]
    if not old or None in old or {clause.split('(')[0] for clause in old} != {section}:
        raise ValueError('Source repair requires an already bound operative section')
    if any(clause not in supported for clause in proposed):
        raise ValueError('A cited clause is absent from the exact repaired source span')
    canonical = [supported[clause] for clause in proposed]
    if len(set(canonical)) != len(canonical):
        raise ValueError('Source correction requires unique explicit clause references')
    if any(clause not in supported or not any(value == supported[clause] or value.startswith(supported[clause] + '(')
            for value in canonical) for clause in old):
        raise ValueError('Source correction must retain the original clause reference')
    prefix = candidate.page_or_section.split('§', 1)[0].rstrip(' ;')
    return {'evidence_quote':exact, 'page_or_section':prefix+'; §'+'; §'.join(canonical)}


def _programme_proofs(pipeline, extraction, payload=()):
    if not getattr(pipeline, '_programme_evidence', False):
        return {}
    if payload:
        return {item['candidate_id']: proof for item in payload
                if (proof := (item.get('source_clause_context') or {}).get('verified_prose_evidence'))}
    from policy_mapping_v2.evidence.plan_commitments import source_contexts

    contexts = source_contexts(extraction.runtime, extraction.actions,
        followups=getattr(pipeline, '_plan_followups', False), structural=True,
        origins={'actions': extraction.action_origin_pages, 'targets': extraction.target_origin_pages})
    return {identity: proof for identity, context in contexts.items()
            if (proof := context.get('verified_prose_evidence'))}


def _explain_linked_evidence(decision, candidate, bundle):
    label = f'Verified linked source ({candidate.page_or_section})'
    if label in decision.explanation or not bundle['linked']:
        return decision
    excerpts = ' '.join(f'“{item["text"]}”' for item in bundle['linked'])
    return decision.model_copy(update={'explanation': f'{decision.explanation} {label}. {excerpts}'})


def resolve_corrections(pipeline, runtime, payload, decisions, extraction):
    factory = getattr(pipeline, 'agent_factory', None)
    proposals = getattr(factory, '_source_correction_proposals', {})
    candidates = {c.candidate_id:c for c in [*extraction.actions,*extraction.targets]}
    programme = _programme_proofs(pipeline, extraction, payload)
    updated = []
    for decision in decisions:
        key = (runtime.record.source_id, decision.candidate_id)
        proposal = proposals.get(key)
        conditional = conditional_source_approval(decision.explanation)
        if decision.validated_outcome == MatchOutcome.EXCLUDE:
            updated.append(decision); continue
        bundle = programme.get(decision.candidate_id)
        if not (proposal or conditional):
            if bundle:
                decision = _explain_linked_evidence(decision, candidates[decision.candidate_id], bundle)
            updated.append(decision); continue
        candidate = candidates[decision.candidate_id]
        verified = getattr(pipeline, '_source_field_overrides', {}).get(key)
        if verified and verified['candidate_sha256'] == digest(candidate.model_dump(mode='json')):
            updated.append(decision); continue
        try:
            if not proposal:
                raise ValueError('Conditional approval omitted its structured source correction')
            expected = candidate.model_dump(mode='json')
            if any(proposal['candidate'].get(k) != v for k,v in expected.items()):
                raise ValueError('Source correction belongs to different candidate fields')
            patch = SourceCorrection.model_validate(proposal['patch'])
            if bundle:
                from policy_mapping_v2.evidence.programme_evidence import verify_programme_patch
                fields, excerpts = verify_programme_patch(candidate, patch, runtime, bundle)
                decision = _explain_linked_evidence(decision, candidate, bundle)
            else:
                fields = verify_patch(candidate, patch, runtime)
                excerpts = []
            pipeline.__dict__.setdefault('_source_field_overrides', {})[key] = {
                'candidate_sha256':digest(expected), 'fields':fields, 'patch':patch.model_dump(mode='json')}
            pipeline._audit().log_event(pipeline_stage='mapping', event_type='SOURCE_CORRECTION_VERIFIED',
                status='PASSED', source_id=key[0], candidate_ids=[key[1]],
                summary='Verified citation repair against the original PDF; queued corrected output fields.',
                payload={'version':VERSION,'before':{k:expected[k] for k in fields},'after':fields,
                         **({'verified_excerpts': excerpts} if excerpts else {})})
            updated.append(decision)
        except (ValueError, KeyError, OSError) as exc:
            pipeline._audit().log_event(pipeline_stage='mapping', event_type='SOURCE_CORRECTION_UNRESOLVED',
                status='WARNING', source_id=key[0], candidate_ids=[key[1]],
                summary='Source-dependent approval could not be verified and cannot be exported unchanged.',
                payload={'version':VERSION,'reason':str(exc),'original_decision':decision.model_dump(mode='json')})
            updated.append(MappingValidationDecision(candidate_id=decision.candidate_id,
                candidate_type=decision.candidate_type, decision=ReviewDecision.REJECT,
                validated_outcome=MatchOutcome.EXCLUDE, error_codes=[ErrorCode.INCOMPLETE_EVIDENCE],
                explanation='Automatic source repair unresolved: '+str(exc)))
    return updated


def settle_source_corrections(pipeline, mapping):
    """Also guard approvals created by late recovery after normal validation."""
    from policy_mapping_v2.core.deterministic_validator import finalize_rows
    updated = resolve_corrections(pipeline, mapping.extraction.runtime, [],
                                  mapping.mapping_validations, mapping.extraction)
    if updated != mapping.mapping_validations:
        mapping.mapping_validations = updated
        mapping.action_rows, mapping.target_rows = finalize_rows(
            country=mapping.extraction.runtime.record.country, actions=mapping.extraction.actions,
            targets=mapping.extraction.targets, action_matches=mapping.action_matches,
            target_matches=mapping.target_matches, mapping_validations=updated,
            roadmap={r['roadmap_action_number']:r for r in pipeline._workflow_context['roadmap_snapshot']})
    return mapping


def retain_source_overrides(pipeline, mapping, retained):
    """Rebind saved, corrected citations when an unchanged validation is reused."""
    from policy_mapping_v2.closure.omission_additions import candidate_ids_by_row

    runtime = mapping.extraction.runtime
    programme = None
    for candidates, name in ((mapping.extraction.actions, 'action_rows'), (mapping.extraction.targets, 'target_rows')):
        by_id = {c.candidate_id: c for c in candidates if c.candidate_id in retained}
        if not by_id:
            continue
        for row, cid in zip(getattr(mapping, name), candidate_ids_by_row(mapping, name), strict=True):
            candidate = by_id.get(cid)
            if candidate is None or (row.evidence_quote, row.page_or_section) == (candidate.evidence_quote, candidate.page_or_section):
                continue
            if programme is None:
                programme = _programme_proofs(pipeline, mapping.extraction)
            values = dict(evidence_quote=row.evidence_quote, source_unit_ids=candidate.source_unit_ids,
                          supports_unchanged_description=True, explanation='Verified citation from the saved mapping checkpoint.')
            if cid in programme and row.page_or_section == candidate.page_or_section:
                from policy_mapping_v2.evidence.programme_evidence import verify_programme_patch
                patch = SimpleNamespace(**values)
                fields, _ = verify_programme_patch(candidate, patch, runtime, programme[cid])
            else:
                patch = SourceCorrection(**values,
                    source_clauses=re.findall(r'§\s*(\d+(?:\([\da-z]+\))*)', row.page_or_section, re.I))
                fields = verify_patch(candidate, patch, runtime)
            pipeline.__dict__.setdefault('_source_field_overrides', {})[(runtime.record.source_id, cid)] = {
                'candidate_sha256': digest(candidate.model_dump(mode='json')), 'fields': fields,
                'patch': values if isinstance(patch, SimpleNamespace) else patch.model_dump(mode='json')}


def apply_source_overrides(pipeline, mapping):
    from policy_mapping_v2.closure.omission_additions import candidate_ids_by_row

    overrides = {**getattr(pipeline, '_omission_locator_proofs', {}), **getattr(pipeline, '_source_field_overrides', {})}
    source_id = mapping.extraction.runtime.record.source_id
    for candidates, name in ((mapping.extraction.actions, 'action_rows'), (mapping.extraction.targets, 'target_rows')):
        relevant = {c.candidate_id: c for c in candidates if (source_id, c.candidate_id) in overrides}
        if not relevant:
            continue
        for row, cid in zip(getattr(mapping, name), candidate_ids_by_row(mapping, name), strict=True):
            if cid not in relevant:
                continue
            value = overrides[(source_id, cid)]
            if digest(relevant[cid].model_dump(mode='json')) != value['candidate_sha256']:
                raise ValueError('Verified source correction belongs to a different revision of the accepted candidate')
            for key, content in value['fields'].items():
                setattr(row, key, content)
            pipeline._audit().log_event(pipeline_stage='mapping', event_type='SOURCE_CORRECTION_APPLIED',
                status='NORMALIZED', source_id=source_id, candidate_ids=[cid],
                summary='Applied verified quote and locator to the output; original candidate remains in the audit.',
                payload=value)
    return mapping
