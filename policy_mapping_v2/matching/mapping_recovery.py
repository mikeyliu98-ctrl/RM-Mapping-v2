"""One focused, receipted Stage 6 review of evidence-backed exclusion conflicts.

Source candidates remain immutable: an instrument correction is a separately
recorded analytical classification, applied to output rows after finalization.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import re
import threading

from pydantic import BaseModel, ConfigDict, Field, create_model, model_validator

from policy_mapping_v2.core.document_processing.payloads import build_candidate_context
from policy_mapping_v2.core.deterministic_validator import (
    normalize_text,
    original_evidence_part,
    validate_candidate_source,
)
from policy_mapping_v2.core.schemas import (
    CandidateType,
    ErrorCode,
    InstrumentType,
    MappingValidationDecision,
    MatchOutcome,
    PolicyActionCandidate,
    PolicyTargetCandidate,
    ReviewDecision,
    RoadmapOptionAssessment,
)

from policy_mapping_v2.matching.exclusion_recovery import VERSION, plan_recovery
from policy_mapping_v2.export.export_schema import UNVERIFIED_INSTRUMENT, WorkflowPolicyActionRow
from policy_mapping_v2.export.secondary_rows import workflow_action_row
from policy_mapping_v2.workflow.storage import atomic_record, digest, read_json

MAX_REVIEWS_PER_DOCUMENT = 12
INSTRUMENT_REVIEW_VERSION = 'independent-instrument-review-v1'
FOCUSED_SCHEMA_VERSION = 'required-roadmap-assessments-v1'
INSTRUMENT_RULES = '''Instrument and Roadmap decision protocol for this controlled workflow:
Determine whether the source independently satisfies every applicable Roadmap criterion, including any
required legal, financing, delivery or other instrument mechanism. Never use the provisional instrument
label as evidence that a required mechanism exists. If an action passes and only its instrument label
is unsupported, return the supported linkage with APPROVE or REVISE and WRONG_INSTRUMENT as the only error
code. G6 (instrument type) is the only permitted failed gate for this result. In explanation state the source
mechanism that makes the linkage pass.
Python records the instrument as Unverified unless there is a verified source-bound correction.
This is the exception to instructions to exclude over instrument metadata. If source validity, a Roadmap
criterion, or a required mechanism fails, give that substantive failure and exclude or choose a fully
supported alternative. This exception never applies to a target or to an evidence or locator correction.
'''.strip()
RULES = f'''Focused exclusion review, version {VERSION}:
Reconsider only the supplied verified candidate. Earlier judgments are fallible;
their presence is not evidence for either inclusion or exclusion. Apply the full
supplied authoritative Roadmap criteria, including required components, scope,
disqualifiers and outcome. Record an assessment for EVERY supplied option, with a
full component_assessment for every passing option (null for rejected options). A
domain Other requires a substantive contribution to its stated Roadmap outcome;
assess the specific actions in that domain first and use Other only when none
passes. Generic sector relevance or the name of an institution is insufficient.
If focused_comparison_action_numbers is supplied, compare each named pathway
with the earlier decision, including other domains' Other criteria. Test the
actual intervention and outcome before retaining a broader classification.
The comparison hint cannot satisfy a criterion by itself. For a target, judge
the stated quantitative commitment with the original unit, denominator, scale
and time period. A neighboring indicator or programme ambition cannot supply a
missing value or justify a secondary linkage. Report a secondary specific
Action only when the same target directly measures that distinct outcome.
Read source_clause_context roles and source_precedence: the original operative
provision controls its actual locator. A conflicting memorandum or definition
cross-reference does not invalidate the independently verified original clause.
Use governing headings, applicable principles, mandates and definitions only to
resolve what this measure actually does. Sibling functions are related context,
not automatic proof that this candidate has their outcome. Do not invent an
outcome or borrow an unrelated obligation to make a match pass.
When the source context identifies an operative mechanism, explicitly test the
listed comparison options. Determine whether the duty directly enables the
corresponding outcome in its governing programme. A legal duty alone does not
establish any downstream result, and the comparison hint is not an approval.
Assess the Roadmap fit of the source-backed action independently of the
provisional instrument label. If that label is wrong and correction is allowed,
provide a source-supported correction separately from the Roadmap decision. If you retain
Public investment after an instrument objection, the action's own evidence must
show a financing or spending mechanism.
Return a short exact basis quote from the supplied evidence or verified source
context for a correction. If corrected_instrument_type is null, return an empty
instrument_basis_quote; any unused basis is retained only as audit metadata.
Establishing a centre or laboratory alone is not proof
of Public investment: that label requires an explicit financing/spending measure.
Preserve candidate ID, type, wording, source quote, pages, quantities and locators.
Return a concrete analytical decision. Never request human review. An API failure
is a technical failure, not a reason to approve or exclude a policy measure.
'''.strip()

_FUNDING_LANGUAGE = re.compile(
    r'\b(?:invest(?:s|ed|ing)?|public investments?|fund(?:s|ing|ed)?|financ(?:e|es|ed|ing)|'
    r'budgets?|appropriations?|spend(?:s|ing)?)\b',
    re.IGNORECASE,
)


class OptionAssessment(BaseModel):
    model_config = ConfigDict(extra='forbid')
    roadmap_action_number: str
    passes: bool
    explanation: str = Field(min_length=5)
    component_assessment: RoadmapOptionAssessment | None


class ExclusionReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: MappingValidationDecision
    criteria_assessments: list[OptionAssessment]
    corrected_instrument_type: InstrumentType | None
    instrument_basis_quote: str

    @model_validator(mode='after')
    def complete_decision(self):
        d = self.decision
        if ErrorCode.HUMAN_REVIEW_REQUIRED in d.error_codes:
            raise ValueError('Focused review must return a completed analytical decision')
        if d.decision == ReviewDecision.REJECT and d.validated_outcome != MatchOutcome.EXCLUDE:
            raise ValueError('Rejected review must be excluded')
        if d.validated_outcome == MatchOutcome.EXCLUDE and d.decision != ReviewDecision.REJECT:
            raise ValueError('Excluded review must be rejected')
        return self


class FocusedAssessment(BaseModel):
    model_config = ConfigDict(extra='forbid')
    passes: bool
    explanation: str = Field(min_length=5)
    component_assessment: RoadmapOptionAssessment | None


def focused_task_text(schema_version):
    return RULES + ('\n\nFill each required rm_CODE assessment key independently.'
                    if schema_version == FOCUSED_SCHEMA_VERSION else '')


def focused_output_model(ticket, schema_version):
    if schema_version != FOCUSED_SCHEMA_VERSION:
        return ExclusionReview
    fields = {f'rm_{row["roadmap_action_number"]}': (FocusedAssessment, ...)
              for row in ticket.original_payload['roadmap_options']}
    inventory = create_model('FocusedRoadmapInventory', __config__=ConfigDict(extra='forbid'), **fields)
    return create_model('ExclusionReview', __config__=ConfigDict(extra='forbid'),
        decision=(MappingValidationDecision, ...), criteria_assessments=(inventory, ...),
        corrected_instrument_type=(InstrumentType | None, ...), instrument_basis_quote=(str, ...))


def canonical_focused_response(reply):
    if isinstance(reply, ExclusionReview):
        return reply
    raw = reply.model_dump(mode='json')
    raw['criteria_assessments'] = [{'roadmap_action_number': key.removeprefix('rm_'), **value}
                                   for key, value in raw['criteria_assessments'].items()]
    decision = raw['decision']
    if (decision['validated_outcome'] == MatchOutcome.EXCLUDE.value and not decision['roadmap_action_number']
            and not decision['second_roadmap_action_number'] and decision['error_codes']
            and not any(item['passes'] for item in raw['criteria_assessments'])):
        # An agent can approve the previous exclusion. Keep its scope and reason.
        decision['decision'] = ReviewDecision.REJECT.value
    return ExclusionReview.model_validate(raw)


def _is_other(row):
    return bool(row.get('domain_other_action')) or str(
        row.get('roadmap_action_in_brief', '')).strip().casefold() == 'other'


def _full_components(part, code):
    return (part is not None and part.roadmap_action_number == code and not part.failure_codes
            and not part.disqualifier_triggered and not part.stronger_candidate_exists
            and all(getattr(part, name) is True or getattr(part, name) == 'not_applicable'
                    for name in ('intervention_match', 'object_match', 'outcome_match',
                                 'actor_or_beneficiary_match', 'scale_match', 'mechanism_match',
                                 'mandatory_qualifiers_match')))


def gate_ids(gates):
    """Canonical gate IDs: models write 'G6 (Instrument type)' or 'G6: reason' for 'G6'."""
    return {match[0] if (match := re.match(r'\s*(G\d{1,2})\b', str(gate))) else str(gate) for gate in gates}


def _only_instrument_metadata(decision, *, canonical=False):
    gates = gate_ids(decision.failed_gates) if canonical else set(decision.failed_gates)
    return (decision.candidate_type == CandidateType.ACTION and gates <= {'G6'}
            and set(decision.error_codes) <= {ErrorCode.WRONG_INSTRUMENT})


def validate_review(reply, ticket, catalog, *, separate_instrument=False, lenient_instrument=False):
    """No source edits, unknown codes, unevaluated criteria or automatic Other.

    ``lenient_instrument`` (recall-balance profile): the instrument label never
    fails a review. An inclusion whose every selected criterion passes stands;
    an unsupported label correction is dropped and the label becomes Unverified.
    """
    d = reply.decision
    if d.candidate_id != ticket.candidate_id or d.candidate_type.value != ticket.candidate_type:
        raise ValueError('Focused review changed candidate identity')
    options = {r['roadmap_action_number']: r for r in ticket.original_payload['roadmap_options']}
    assessed = {a.roadmap_action_number: a for a in reply.criteria_assessments}
    if len(assessed) != len(reply.criteria_assessments) or set(assessed) != set(options):
        raise ValueError('Focused review must assess every supplied criterion exactly once')
    for code, row in options.items():
        if code not in catalog or digest(row) != digest(catalog[code]):
            raise ValueError('Focused review did not receive authoritative full criteria')
        assessment = assessed[code]
        if assessment.passes:
            part = assessment.component_assessment
            if not _full_components(part, code):
                raise ValueError('Passing criterion requires a consistent full component assessment')
            if code in ticket.comparison_action_numbers and any(
                    getattr(part, name) is not True for name in ('intervention_match', 'object_match',
                                                                  'mechanism_match', 'outcome_match')):
                raise ValueError('A competing pathway requires a supported intervention, object, mechanism and outcome')
    selected = {code for code in (d.roadmap_action_number, d.second_roadmap_action_number) if code}
    if ticket.candidate_type == 'policy_action' and d.second_roadmap_action_number:
        raise ValueError('An action has one primary Roadmap linkage')
    if d.second_roadmap_action_number and (d.second_roadmap_action_number == d.roadmap_action_number
            or _is_other(options.get(d.second_roadmap_action_number, {}))):
        raise ValueError('A secondary target linkage must be a distinct specific Action')
    if d.validated_outcome == MatchOutcome.EXCLUDE:
        if selected or any(a.passes for a in assessed.values()):
            raise ValueError('Exclusion conflicts with a passing option')
    elif not selected or not selected <= options.keys() or any(not assessed[c].passes for c in selected):
        raise ValueError('Focused review selected unsupported or failed criteria')
    for code in selected:
        row = options[code]
        if _is_other(row) and any(a.passes and not _is_other(options[c]) for c, a in assessed.items()):
            raise ValueError('Other cannot displace a passing specific action')
    if sum(_is_other(options[c]) for c in selected) > 1:
        raise ValueError('Choose the strongest supported Other alternative')
    if (separate_instrument and selected and d.candidate_type == CandidateType.ACTION
            and ErrorCode.WRONG_INSTRUMENT in d.error_codes and not lenient_instrument):
        if not ticket.allow_instrument_repair or not _only_instrument_metadata(d):
            raise ValueError('Instrument status cannot waive a failed source or Roadmap gate')
    try:
        _validate_instrument(reply, ticket)
    except ValueError:
        if not (lenient_instrument or (separate_instrument and selected and ticket.allow_instrument_repair
                                       and _only_instrument_metadata(d))):
            raise
    return reply


def _validate_instrument(reply, ticket):
    d = reply.decision
    corrected = reply.corrected_instrument_type
    if corrected is not None:
        if ticket.candidate_type != 'policy_action':
            raise ValueError('Targets do not have an instrument classification')
        if not ticket.allow_instrument_repair:
            raise ValueError('Instrument correction was not authorized for this review')
        original = ticket.original_candidate['instrument_type']
        if corrected.value == original:
            raise ValueError('Instrument correction must change the provisional label')
        # Match within one verified passage, never by concatenating unrelated text.
        passages = [original_evidence_part(ticket.original_candidate['evidence_quote'])]
        clause = ticket.original_payload.get('source_clause_context') or {}
        table = ticket.original_payload.get('source_table_commitment') or {}
        passages.extend(value for value in (clause.get('governing_text'), table.get('activity'))
                        if isinstance(value, str))
        quote = normalize_text(reply.instrument_basis_quote)
        if not quote or not any(_basis_matches(quote, p) for p in passages):
            raise ValueError('Instrument correction lacks a source-bound basis quote')
        if corrected == InstrumentType.PUBLIC_INVESTMENT and not _FUNDING_LANGUAGE.search(reply.instrument_basis_quote):
            raise ValueError('Public investment requires explicit source financing or spending')
    elif (ticket.allow_instrument_repair and d.validated_outcome != MatchOutcome.EXCLUDE
          and ticket.original_candidate.get('instrument_type') == InstrumentType.PUBLIC_INVESTMENT.value
          and not _FUNDING_LANGUAGE.search(ticket.original_candidate['evidence_quote'])):
        raise ValueError('A flagged Public investment label needs financing evidence or a supported correction')


def _basis_matches(quote, passage):
    source = normalize_text(passage)
    if quote in source:
        return True
    # Allow an OCR word to be joined within one verified passage. The
    # rest of the characters, including punctuation and numbers, stay exact.
    parts = re.split(r'([^\W\d_]+)', quote)
    pattern = ''.join(r'\s*'.join(map(re.escape, part)) if i % 2 else re.escape(part)
                      for i, part in enumerate(parts))
    return bool(re.search(r'(?<!\w)' + pattern + r'(?!\w)', source))


def _identity(pipeline, runtime):
    ctx = pipeline._workflow_context
    parameters = deepcopy(ctx.get('settings', {}).get('agents', {}).get('agent5') or {
        'model': pipeline.models.agent_5_model,
        'reasoning_effort': None if pipeline.models.agent_5_reasoning == 'none'
                            else pipeline.models.agent_5_reasoning})
    return {'version': VERSION, 'source_id': runtime.record.source_id,
        'focused_schema_version': (getattr(getattr(pipeline, 'agent_factory', None), 'profile', None) or {}).get('focused_schema_version'),
        'instrument_review_version': INSTRUMENT_REVIEW_VERSION if independent_instrument_enabled(pipeline) else None,
        'source_pdf_sha256': runtime.record.authoritative_pdf_sha256,
        'profile_sha256': ctx.get('profile_sha256'),
        'rules_version': ctx.get('rules_version'),
        'model_configuration_sha256': digest(ctx.get('model_configuration', {})),
        'instructions_sha256': digest(RULES),
        'roadmap_sha256': digest(ctx['roadmap_snapshot']),
        'agent_5_model': pipeline.models.agent_5_model,
        'agent_5_reasoning': pipeline.models.agent_5_reasoning,
        'agent_5_parameters': parameters}


def _checkpoint(pipeline, runtime):
    root = pipeline._workflow_context.get('run_dir')
    identity = _identity(pipeline, runtime)
    source_key = digest(runtime.record.source_id)[:16]
    path = Path(root) / 'checkpoints' / 'exclusion-recovery' / (source_key + '.md') if root else None
    state = read_json(path) if path and path.is_file() else {'identity': identity, 'attempts': {}}
    if state.get('identity') != identity:
        # Model, prompt or criteria changes need their own bounded ledger.
        state = {'identity': identity, 'attempts': {}}
    return path, state


def _source_verified(candidate, runtime):
    errors = validate_candidate_source(candidate, runtime.unit_lookup)
    if errors == [ErrorCode.NON_VERBATIM_QUOTE]:
        from policy_mapping_v2.evidence.table_routing import visual_proof
        return visual_proof(candidate, runtime.unit_lookup) is True
    return not errors


def independent_instrument_enabled(pipeline):
    profile = getattr(getattr(pipeline, 'agent_factory', None), 'profile', None)
    return bool(profile and profile.get('instrument_review_version') == INSTRUMENT_REVIEW_VERSION)


def _instrument_override(candidate, label, code, *, basis_quote='', reason='', fingerprint=None):
    return {'candidate_sha256': _candidate_digest(candidate, 'policy_action'),
            'instrument_type': label, 'original_instrument_type': candidate['instrument_type'],
            'basis_quote': basis_quote, 'classification_reason': reason,
            'roadmap_action_number': code, 'fingerprint': fingerprint}


def retain_instrument_overrides(pipeline, prior, retained):
    """Restore the accepted row's classification when its decision is reused."""
    from policy_mapping_v2.closure.omission_additions import candidate_ids_by_row

    candidates = {c.candidate_id: c for c in prior.extraction.actions if c.candidate_id in retained}
    if not candidates:
        return
    source_id = prior.extraction.runtime.record.source_id
    overrides = pipeline.__dict__.setdefault('_mapping_instrument_overrides', {})
    for cid, row in zip(candidate_ids_by_row(prior, 'action_rows'), prior.action_rows, strict=True):
        if cid in candidates and row.instrument_type != candidates[cid].instrument_type:
            overrides[(source_id, cid)] = _instrument_override(candidates[cid].model_dump(mode='json'),
                row.instrument_type, row.links_to_which_Roadmap_Action_number,
                reason='Retained the classification of the source-verified mapping checkpoint.')


def _retain_instrument_disagreements(runtime, items, candidates, source_decisions, decisions, catalog, corrections,
                                     *, canonical=False):
    """Require both reviewers' structured linkage and the original source proof."""
    resolved = []
    for decision in decisions:
        if (decision.candidate_type != CandidateType.ACTION or decision.validated_outcome == MatchOutcome.EXCLUDE
                or ErrorCode.WRONG_INSTRUMENT not in decision.error_codes):
            resolved.append(decision)
            continue
        cid = decision.candidate_id
        item = items[cid]
        candidate = candidates[cid]
        code = decision.roadmap_action_number
        key = (runtime.record.source_id, cid)
        body = candidate.model_dump(mode='json')
        existing = corrections.get(key)
        if (_only_instrument_metadata(decision, canonical=canonical) and decision.decision != ReviewDecision.REJECT
                and existing and existing['roadmap_action_number'] == code
                and existing['candidate_sha256'] == _candidate_digest(body, 'policy_action')):
            item['roadmap_shortlist_control']['independent_instrument_status'] = existing['instrument_type']
            resolved.append(decision)
            continue
        first = item['initial_match_decision']
        options = {row['roadmap_action_number']: row for row in item['roadmap_options']}
        assessments = [RoadmapOptionAssessment.model_validate(part) for part in first.get('evaluated_options', [])
                       if part['roadmap_action_number'] == code]
        if (_only_instrument_metadata(decision, canonical=canonical) and decision.decision != ReviewDecision.REJECT
                and decision.second_roadmap_action_number is None
                and first.get('outcome') in {'High', 'Medium', 'Low'} and first.get('roadmap_action_number') == code
                and code in options and options[code] == catalog.get(code)
                and len(assessments) == 1 and _full_components(assessments[0], code)
                and source_decisions.get(cid) != ReviewDecision.REJECT
                and candidate.source_id == runtime.record.source_id and _source_verified(candidate, runtime)):
            corrections[key] = _instrument_override(body, UNVERIFIED_INSTRUMENT, code, reason=decision.explanation)
            item['roadmap_shortlist_control']['instrument_objection'] = True
            item['roadmap_shortlist_control']['independent_instrument_status'] = UNVERIFIED_INSTRUMENT
            resolved.append(decision)
        else:
            resolved.append(decision.model_copy(update={'decision': ReviewDecision.REJECT,
                'validated_outcome': MatchOutcome.EXCLUDE, 'roadmap_action_number': None,
                'second_roadmap_action_number': None, 'explanation': decision.explanation +
                ' Independent evidence and full criterion checks are required before exporting with an unverified instrument.'}))
    return resolved


def _review_binding(ticket, identity):
    return {'fingerprint': ticket.fingerprint,
            'source_pdf_sha256': identity['source_pdf_sha256'],
            'parameters_sha256': digest(identity['agent_5_parameters']),
            **({'comparison_action_numbers': list(ticket.comparison_action_numbers)}
               if ticket.comparison_action_numbers else {})}


def _request_candidate(request):
    """Resolve the one source-isolated candidate, including lossless compaction."""
    candidates = []
    for message in request.get('logical', {}).get('input', []):
        for part in message.get('content', []):
            if part.get('type') != 'input_text':
                continue
            try:
                body = json.loads(part.get('text', ''))
            except (ValueError, TypeError):
                continue
            if not isinstance(body, dict) or 'candidates' not in body:
                continue
            if not isinstance(body['candidates'], list) or not all(isinstance(c, dict) for c in body['candidates']):
                raise ValueError('Focused review candidate inventory is malformed')
            isolation = body.get('document_isolation') or {}
            shared = body.get('shared_roadmap_criteria') or {}
            for original in body['candidates']:
                item = deepcopy(original)
                def resolve(rows):
                    if not isinstance(rows, list):
                        raise ValueError('Focused review has an invalid criteria inventory')
                    return [deepcopy(shared[row]) if isinstance(row, str) else row for row in rows]
                item['roadmap_options'] = resolve(item.get('roadmap_options'))
                control = item.get('roadmap_shortlist_control') or {}
                for field in ('original_python_shortlist', 'agents_3_4_supplied_roadmap_options'):
                    if field in control:
                        control[field] = resolve(control[field])
                candidates.append((isolation.get('source_id'), item))
    if len(candidates) != 1:
        raise ValueError('Focused review must bind exactly one candidate')
    return candidates[0]


def _saved_review(prior, identity, ticket):
    """A local summary alone is not proof that a paid review completed."""
    from policy_mapping_v2.workflow.policy_cache import parse_saved_response
    receipt = prior.get('receipt') or {}
    call_path = Path(receipt.get('call_file', '')).resolve()
    if not call_path.is_file():
        raise ValueError('Focused review has no completed provider receipt')
    call = read_json(call_path)
    request_path = (call_path.parent.parent / call['input_file']).resolve()
    if call_path.parent.parent not in request_path.parents:
        raise ValueError('Focused review input escaped its recorded workflow')
    request = read_json(request_path)
    logical = request.get('logical') or {}
    parameters = identity['agent_5_parameters']
    expected_reasoning = parameters.get('reasoning_effort')
    task_texts = [part.get('text') for message in logical.get('input', [])
                  for part in message.get('content', []) if part.get('type') == 'input_text']
    if (call.get('status') != 'succeeded' or call.get('schema_name') != ExclusionReview.__name__
            or call.get('source_id') != identity['source_id']
            or call.get('request_id') != receipt.get('request_id')
            or call.get('input_sha256') != receipt.get('input_sha256')
            or digest(request) != receipt.get('input_sha256')
            or digest(call.get('response')) != receipt.get('response_sha256')
            or call.get('parameters') != identity['agent_5_parameters']
            or logical.get('model') != parameters.get('model')
            or (logical.get('reasoning') or {}).get('effort') != expected_reasoning
            or 'max_output_tokens' in parameters and logical.get('max_output_tokens') != parameters['max_output_tokens']
            or focused_task_text(identity.get('focused_schema_version')) not in task_texts
            or identity.get('profile_sha256') and call.get('profile_sha256') != identity['profile_sha256']):
        raise ValueError('Focused review receipt changed or belongs to another source or profile')
    source_id, candidate = _request_candidate(request)
    if (source_id != identity['source_id']
            or candidate.get('candidate_id') != ticket.candidate_id
            or candidate.get('candidate_type') != ticket.candidate_type
            or _candidate_digest(candidate, ticket.candidate_type) !=
               _candidate_digest(ticket.original_candidate, ticket.candidate_type)
            or candidate.get('roadmap_options') != ticket.original_payload.get('roadmap_options')
            or any(candidate.get(key) != ticket.original_payload.get(key) for key in (
                'source_clause_context', 'source_table_commitment'))
            or candidate.get('focused_comparison_action_numbers', []) != list(ticket.comparison_action_numbers)
            or candidate.get('focused_review_binding') != _review_binding(ticket, identity)):
        raise ValueError('Focused review request differs from the current candidate, evidence or criteria')
    parsed = parse_saved_response(call, focused_output_model(ticket, identity.get('focused_schema_version')))
    reply = canonical_focused_response(parsed[0]) if parsed else None
    if reply is None or reply.model_dump(mode='json') != prior.get('response'):
        raise ValueError('Focused review does not match its original provider response')
    return reply


def review_exclusions(pipeline, runtime, payload, decisions, extraction):
    """Failed optional recovery preserves prior decisions; cancellation still stops."""
    from policy_mapping_v2.matching.automatic_review import focused_comparisons_enabled

    from policy_mapping_v2.matching import recall_balance
    from policy_mapping_v2.matching.exclusion_recovery import instrument_ticket

    compare_pathways = focused_comparisons_enabled(pipeline)
    separate_instrument = independent_instrument_enabled(pipeline)
    uncapped = lenient = recall_balance.enabled(pipeline)
    catalog = {r['roadmap_action_number']: r for r in pipeline._workflow_context['roadmap_snapshot']}
    candidates = {c.candidate_id: c for c in [*extraction.actions, *extraction.targets]}
    items = {item['candidate_id']: item for item in payload}
    replacements, corrections = {}, {}
    if separate_instrument:
        corrections.update(getattr(pipeline, '_mapping_instrument_overrides', {}))
        source_decisions = {d.candidate_id: d.decision for d in extraction.extraction_decisions}
        decisions = _retain_instrument_disagreements(runtime, items, candidates, source_decisions,
                                                     decisions, catalog, corrections, canonical=lenient)
    excluded = {d.candidate_id for d in decisions if d.validated_outcome == MatchOutcome.EXCLUDE}
    possible_payload = []
    locator_bound = set()
    for item in payload:
        if not compare_pathways and item['candidate_id'] not in excluded:
            continue
        context = item.get('source_clause_context') or {}
        locator = context.get('locator_verification') or {}
        planned = item
        if (locator.get('status') == 'verified'
                and locator.get('source_pdf_sha256') == runtime.record.authoritative_pdf_sha256):
            locator_bound.add(item['candidate_id'])
            planned = {**item, 'exclusion_recovery_evidence': {
                **item.get('exclusion_recovery_evidence', {}), 'verified_locator_conflict': True}}
        possible_payload.append(planned)
    # Cheap eligibility is not a source waiver. It only identifies which
    # candidates could need an expensive source/visual-receipt verification.
    # Ordinary agreed exclusions and included rows need no repeat source scan.
    possible = plan_recovery(possible_payload, decisions, source_id=runtime.record.source_id,
        verified_source_ids=candidates, extraction_decisions=extraction.extraction_decisions,
        source_pdf_sha256=runtime.record.authoritative_pdf_sha256, max_candidates=len(possible_payload),
        compare_pathways=compare_pathways, prefer_roadmap=separate_instrument, uncapped_instrument=uncapped)
    preflight_skips = {item['candidate_id']: item for item in possible.diagnostics
                       if item['status'] == 'SKIPPED'}
    verified = {ticket.candidate_id for ticket in possible.tickets
                if _source_verified(candidates[ticket.candidate_id], runtime)}
    for item in payload:
        if item['candidate_id'] in verified & locator_bound:
            # Publish the locator exception only after independent source checks.
            item.setdefault('exclusion_recovery_evidence', {})['verified_locator_conflict'] = True
    path, state = _checkpoint(pipeline, runtime)
    attempts = state['attempts']
    log = pipeline._audit()
    # Reuse completed reviews only under the same evidence, rules and settings.
    current = plan_recovery(payload, decisions, source_id=runtime.record.source_id,
        verified_source_ids=verified, extraction_decisions=extraction.extraction_decisions,
        source_pdf_sha256=runtime.record.authoritative_pdf_sha256, max_candidates=len(payload),
        compare_pathways=compare_pathways, prefer_roadmap=separate_instrument, uncapped_instrument=uncapped)
    for ticket in current.tickets:
        prior = attempts.get(ticket.fingerprint, {})
        if prior.get('status') != 'COMPLETE':
            continue
        try:
            reply = validate_review(_saved_review(prior, state['identity'], ticket), ticket, catalog,
                                    separate_instrument=separate_instrument, lenient_instrument=lenient)
            _accept(reply, ticket, items, replacements, corrections, separate_instrument=separate_instrument,
                    lenient=lenient)
            log.log_event(pipeline_stage='mapping', event_type='EXCLUSION_REVIEW_REUSED', status='COMPLETE',
                source_id=runtime.record.source_id, candidate_ids=[ticket.candidate_id],
                summary='Reused the completed focused review for unchanged evidence and settings.',
                payload={'fingerprint': ticket.fingerprint})
        except (ValueError, KeyError, OSError) as exc:
            # A corrupt or obsolete checkpoint is not a valid decision or a free retry.
            log.log_event(pipeline_stage='mapping', event_type='EXCLUSION_REVIEW_REUSE_REJECTED', status='WARNING',
                source_id=runtime.record.source_id, candidate_ids=[ticket.candidate_id],
                summary='Stored focused review could not be verified; retained the prior decision without another request.',
                payload={'fingerprint': ticket.fingerprint, 'error': str(exc)})
            continue
    counted = [a for a in attempts.values() if not (uncapped and instrument_ticket(a.get('ticket') or {}))]
    remaining = max(0, MAX_REVIEWS_PER_DOCUMENT - len(counted))
    plan = plan_recovery(payload, decisions, source_id=runtime.record.source_id,
        verified_source_ids=verified, extraction_decisions=extraction.extraction_decisions,
        attempted_fingerprints=attempts, max_candidates=remaining,
        source_pdf_sha256=runtime.record.authoritative_pdf_sha256, compare_pathways=compare_pathways,
        prefer_roadmap=separate_instrument, uncapped_instrument=uncapped)
    # Distinguish an ordinary agreed exclusion from a failed source check.
    # A candidate skipped before verification never entered the verified set.
    diagnostics = [
        preflight_skips.get(item['candidate_id'], item) if item['reason'] == 'SOURCE_NOT_VERIFIED' else item
        for item in plan.diagnostics
    ]
    log.log_event(pipeline_stage='mapping', event_type='EXCLUSION_RECOVERY_PLAN',
        status='WARNING' if plan.deferred_candidate_ids else 'RECORDED', source_id=runtime.record.source_id,
        summary='Selected source-verified decisions for bounded focused review.',
        payload={'version': VERSION, 'maximum_reviews': MAX_REVIEWS_PER_DOCUMENT,
                 'instrument_reviews_uncapped': uncapped,
                 'eligible_count': plan.eligible_count, 'diagnostics': diagnostics,
                 'deferred_candidate_ids': plan.deferred_candidate_ids})
    lock = threading.Lock()

    def save():
        if path:
            atomic_record(path, state)

    def one(ticket):
        pipeline._workflow_context.get('check_cancel', lambda: None)()
        # Durable dispatch intent prevents an interrupted run repeating paid work.
        with lock:
            attempts[ticket.fingerprint] = {'status': 'STARTED', 'ticket': ticket.to_dict()}
            save()
        log.log_event(pipeline_stage='mapping', event_type='EXCLUSION_REVIEW_STARTED', status='RUNNING',
            source_id=runtime.record.source_id, candidate_ids=[ticket.candidate_id],
            page_ids=list(ticket.source_unit_ids), summary='Rechecking a source-verified decision.',
            payload={'fingerprint': ticket.fingerprint, 'triggers': ticket.triggers})
        try:
            from policy_mapping_v2.core.agents import ResultValidationAgent
            agent = pipeline._new_agent(ResultValidationAgent, prompt_name='mapping_validation',
                model=pipeline.models.agent_5_model, reasoning_effort=pipeline.models.agent_5_reasoning,
                api_key=pipeline.api_key, audit_logger=log)
            body = {**deepcopy(ticket.original_payload), 'previous_validation': ticket.original_validation,
                    'focused_review_triggers': list(ticket.triggers),
                    'focused_review_binding': _review_binding(ticket, state['identity']),
                    'focused_comparison_action_numbers': list(ticket.comparison_action_numbers),
                    'instrument_correction_allowed': ticket.allow_instrument_repair}
            receipt = {}
            schema_version = state['identity'].get('focused_schema_version')
            reply = agent.structured_call(input_items=build_candidate_context(
                source_id=runtime.record.source_id, candidates=[body], unit_lookup=runtime.unit_lookup,
                task_text=focused_task_text(schema_version)),
                output_model=focused_output_model(ticket, schema_version), receipt=receipt,
                audit_context={'pipeline_stage': 'agent_5_exclusion_recovery',
                    'source_id': runtime.record.source_id, 'candidate_ids': [ticket.candidate_id],
                    'page_ids': list(ticket.source_unit_ids), 'recovery_fingerprint': ticket.fingerprint})
            reply = canonical_focused_response(reply)
            validate_review(reply, ticket, catalog, separate_instrument=separate_instrument,
                            lenient_instrument=lenient)
            with lock:
                attempts[ticket.fingerprint].update(status='COMPLETE', response=reply.model_dump(mode='json'),
                                                    receipt=receipt)
                save()
                _accept(reply, ticket, items, replacements, corrections, separate_instrument=separate_instrument,
                        lenient=lenient)
            log.log_event(pipeline_stage='mapping', event_type='EXCLUSION_REVIEW_COMPLETED', status='COMPLETE',
                source_id=runtime.record.source_id, candidate_ids=[ticket.candidate_id],
                summary='Completed focused review; original evidence and both judgments retained.',
                payload={'fingerprint': ticket.fingerprint, 'original_validation': ticket.original_validation,
                         'review': reply.model_dump(mode='json')})
        except Exception as exc:
            with lock:
                attempts[ticket.fingerprint].update(status='FAILED', error=str(exc))
                save()
            log.log_event(pipeline_stage='mapping', event_type='EXCLUSION_REVIEW_FAILED', status='WARNING',
                source_id=runtime.record.source_id, candidate_ids=[ticket.candidate_id],
                summary='Focused review failed; retained the previous decision without another analytical retry.',
                payload={'fingerprint': ticket.fingerprint, 'error': str(exc)})

    if plan.tickets:
        # Uncapped instrument reviews made four-at-a-time the slowest part of Stage 6.
        width = (min(16, int(getattr(pipeline._workflow_context.get('page_scheduler'), 'limit', 8)))
                 if uncapped else 4)
        with ThreadPoolExecutor(max_workers=min(width, len(plan.tickets)), thread_name_prefix='exclusion-review') as pool:
            list(pool.map(one, plan.tickets))
    pipeline.__dict__.setdefault('_mapping_instrument_overrides', {}).update(corrections)
    resolved = [replacements.get(d.candidate_id, d) for d in decisions]
    if compare_pathways:
        for i, decision in enumerate(resolved):
            if decision.validated_outcome == MatchOutcome.EXCLUDE or decision.candidate_id in replacements:
                continue
            control = items.get(decision.candidate_id, {}).get('roadmap_shortlist_control', {})
            if control.get('instrument_objection') and not control.get('independent_instrument_status'):
                resolved[i] = decision.model_copy(update={'explanation': decision.explanation +
                    ' Instrument classification remains provisional after a source-backed objection.'})
    return resolved


def _accept(reply, ticket, items, replacements, corrections, *, separate_instrument=False, lenient=False):
    contested = ErrorCode.WRONG_INSTRUMENT in reply.decision.error_codes
    if lenient and contested and reply.decision.roadmap_action_number:
        # The label is recorded separately; the accepted linkage carries no instrument failure.
        codes = [code for code in reply.decision.error_codes if code != ErrorCode.WRONG_INSTRUMENT]
        gates = [gate for gate in reply.decision.failed_gates if gate_ids([gate]) != {'G6'}]
        reply = reply.model_copy(update={'decision': reply.decision.model_copy(
            update={'error_codes': codes, 'failed_gates': gates})})
    replacements[ticket.candidate_id] = reply.decision
    item = items[ticket.candidate_id]
    control = item.setdefault('roadmap_shortlist_control', {})
    control['criteria_evaluated_numbers'] = sorted(set(control.get('criteria_evaluated_numbers', [])) |
        {a.roadmap_action_number for a in reply.criteria_assessments})
    key = (ticket.source_id, ticket.candidate_id)
    if reply.decision.validated_outcome == MatchOutcome.EXCLUDE or not ticket.allow_instrument_repair:
        return
    reason = ''
    corrected = reply.corrected_instrument_type
    if lenient and corrected is not None and corrected.value == ticket.original_candidate.get('instrument_type'):
        return  # The reviewer confirmed the original label.
    if lenient and corrected is None and not contested \
            and not items[ticket.candidate_id].get('roadmap_shortlist_control', {}).get('independent_instrument_status'):
        return  # The label was not contested in this review.
    try:
        _validate_instrument(reply, ticket)
    except ValueError as exc:
        if not separate_instrument:
            raise
        label, reason = UNVERIFIED_INSTRUMENT, str(exc)
    else:
        if reply.corrected_instrument_type:
            label = reply.corrected_instrument_type.value
        elif separate_instrument:
            label, reason = UNVERIFIED_INSTRUMENT, 'No source-bound correction was verified for the contested classification.'
        else:
            return
    corrections[key] = _instrument_override(ticket.original_candidate, label, reply.decision.roadmap_action_number,
                                             basis_quote=reply.instrument_basis_quote, reason=reason,
                                             fingerprint=ticket.fingerprint)


def _candidate_digest(body, kind):
    model = PolicyActionCandidate if kind == 'policy_action' else PolicyTargetCandidate
    return digest({k: v for k, v in body.items() if k in model.model_fields})


def apply_instrument_overrides(pipeline, mapping):
    """Apply derived classifications without altering Stage 5 source receipts."""
    from policy_mapping_v2.closure.omission_additions import candidate_ids_by_row

    overrides = getattr(pipeline, '_mapping_instrument_overrides', {})
    source_id = mapping.extraction.runtime.record.source_id
    candidates = {candidate.candidate_id: candidate for candidate in mapping.extraction.actions}
    if not any((source_id, cid) in overrides for cid in candidates):
        return mapping
    for index, cid in enumerate(candidate_ids_by_row(mapping, 'action_rows')):
        value = overrides.get((source_id, cid))
        row = mapping.action_rows[index]
        if (not value or row.links_to_which_Roadmap_Action_number != value['roadmap_action_number']
                or _candidate_digest(candidates[cid].model_dump(mode='json'), 'policy_action') != value['candidate_sha256']):
            continue
        label = value['instrument_type']
        unresolved = label == UNVERIFIED_INSTRUMENT
        wording = 'Instrument classification is unverified.'
        if unresolved and wording not in row.explanation:
            row.explanation = f'{row.explanation} {wording}'
        mapping.action_rows[index] = workflow_action_row({**row.model_dump(), 'instrument_type': label})
        pipeline._audit().log_event(pipeline_stage='mapping', source_id=source_id, candidate_ids=[cid],
            event_type='INSTRUMENT_CLASSIFICATION_UNVERIFIED' if unresolved else 'INSTRUMENT_CLASSIFICATION_CORRECTED',
            status='WARNING' if unresolved else 'NORMALIZED',
            summary=('Recorded an unverified instrument for a source-supported Roadmap match.' if unresolved else
                     'Corrected the output classification while preserving the source candidate and visual proof.'),
            payload=value)
    return mapping
