"""Workflow-local, bounded Agent 5 voting; production agents remain unchanged."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from types import SimpleNamespace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from policy_mapping_v2.core.document_processing.payloads import build_candidate_context
from policy_mapping_v2.core.schemas import (
    CandidateType,
    ErrorCode,
    MappingValidationDecision,
    MatchOutcome,
    ReviewDecision,
)

VERSION = 'automatic-review-v2'
RULES = '''Automatic review supplement (takes precedence over older human-review routing):
Resolve analytical disagreements automatically; never ask for human review. A failed
request is a technical failure, not evidence that a policy measure is irrelevant.
Capitalization, harmless punctuation and OCR whitespace differences are warnings,
not grounds to exclude an otherwise supported measure. Preserve the original quote
and log the discrepancy. Numbers, units, negation, actors and obligations must remain
source-grounded; these are not cosmetic differences.
For broad/general actions, retain one fuller source-supported measure, including its
integral implementation steps, rather than splitting off every supporting phrase.
Use the relevant specific Roadmap Action where supported, otherwise the relevant
domain Other when a substantive sector contribution is supported by the complete
evidence. Improved livestock production technologies and integral feedback systems
can form one livestock-development measure under 1J; a separate numeric KPI is not
required. Do not infer an unrelated outcome, create an action from an institution's
name, or merge distinct actors, obligations, beneficiaries, conditions or targets.
Classify by the intervention: equivalent gender/equal-opportunity governance measures
should be assessed consistently against Inclusive Policies, regardless of institution.
Decide source validity, the policy instrument and Roadmap fit independently. An
incorrect instrument label cannot justify a different Roadmap code. Scope
failure codes to the selected decision. Critiques of rejected alternatives belong
with those alternatives. Compare a credible cross-domain pathway before settling
on Other. For targets, assess the stated metric, unit, denominator, population,
geography and period together. Context may explain the delivery mechanism but
cannot provide a value, baseline or denominator from a different commitment.
'''.strip()


class PositionVote(BaseModel):
    model_config = ConfigDict(extra='forbid')
    selected_position: Literal['MATCH', 'REVIEW']
    explanation: str = Field(min_length=5)


class CompletedReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: MappingValidationDecision

    @model_validator(mode='after')
    def no_human_route(self):
        if ErrorCode.HUMAN_REVIEW_REQUIRED in self.decision.error_codes:
            raise ValueError('Return a source-grounded analytical decision, not a human-review request')
        if self.decision.decision == ReviewDecision.REJECT and self.decision.validated_outcome != MatchOutcome.EXCLUDE:
            raise ValueError('A rejected mapping must have an excluded outcome')
        return self


def recover_decision(pipeline, item, unit_lookup):
    """Recover an invalid analytical response; never count it as an exclusion vote."""
    from policy_mapping_v2.core.agents import ResultValidationAgent
    from policy_mapping_v2.matching.exclusion_recovery import RecoveryTicket
    from policy_mapping_v2.matching.mapping_recovery import (
        ExclusionReview,
        RULES as CRITERIA_RULES,
        _accept,
        _source_verified,
        independent_instrument_enabled,
        validate_review,
    )
    from policy_mapping_v2.workflow.storage import digest
    from policy_mapping_v2.core.schemas import PolicyActionCandidate
    catalog = {row['roadmap_action_number']: row for row in
               pipeline._workflow_context.get('roadmap_snapshot', [])}
    if not catalog:
        raise ValueError('Automatic recovery requires the frozen full Roadmap criteria')
    from policy_mapping_v2.matching import recall_balance
    separate_instrument = independent_instrument_enabled(pipeline)
    lenient = recall_balance.enabled(pipeline)
    allow_instrument = False
    if separate_instrument and item['candidate_type'] == CandidateType.ACTION.value:
        candidate = PolicyActionCandidate.model_validate({key: item[key] for key in PolicyActionCandidate.model_fields
                                                          if key in item})
        allow_instrument = _source_verified(candidate, SimpleNamespace(unit_lookup=unit_lookup))
    ticket = RecoveryTicket(candidate_id=item['candidate_id'], candidate_type=item['candidate_type'],
        source_id=item['source_id'], source_unit_ids=tuple(item.get('source_unit_ids', [])),
        triggers=('INCOMPLETE_ANALYTICAL_REVIEW',), fingerprint=digest(item), original_candidate=item,
        original_match=item.get('initial_match_decision', {}), original_validation={},
        original_payload=item, allow_instrument_repair=allow_instrument, priority=0)
    agent = pipeline._new_agent(ResultValidationAgent, prompt_name='mapping_validation',
        model=pipeline.models.agent_5_model, reasoning_effort=pipeline.models.agent_5_reasoning,
        api_key=pipeline.api_key, audit_logger=pipeline._audit())
    choices, responses, invalid = {}, {}, []
    def review(number):
        reply = agent.structured_call(input_items=build_candidate_context(source_id=item['source_id'],
            candidates=[{**item,'independent_review_number':number,
                'instrument_correction_allowed':allow_instrument}], unit_lookup=unit_lookup,
            task_text=RULES + '\n\n' + CRITERIA_RULES +
            '\nIndependently settle this previously invalid or incomplete mapping response. '
            'Review the supplied complete source and criteria. Return a concrete source-grounded '
            'MappingValidationDecision, with a canonical supplied linkage or a substantive exclusion '
            'reason. A previous request failure is not a reason to exclude a measure. Assess every '
            'supplied Roadmap option exactly once.'),
            output_model=ExclusionReview, audit_context={'pipeline_stage':'agent_5_mapping_recovery',
                'source_id':item['source_id'], 'candidate_ids':[item['candidate_id']],
                'page_ids':item.get('source_unit_ids',[]), 'review_number':number})
        reply = ExclusionReview.model_validate(reply.model_dump(mode='json'))
        return reply, validate_review(reply, ticket, catalog, separate_instrument=separate_instrument,
                                      lenient_instrument=lenient).decision
    # An invalid recovery reply (for example one that skips or repeats a supplied option) used to raise
    # out of the whole document's mapping: run 2026-11-26_11-06-13 lost Stage 6 for all 83 Livestock
    # pages this way. Each review now gets one fresh retry (a distinct request number); a candidate whose
    # reviews all stay invalid is recorded as unresolved instead of failing the document.
    for label, numbers in (('MATCH', (1, 3)), ('REVIEW', (2, 4))):
        for number in numbers:
            try:
                responses[label], choices[label] = review(number)
                break
            except ValueError as exc:  # includes pydantic ValidationError
                invalid.append({'review_number': number, 'error': str(exc)[:500]})
    if invalid:
        pipeline._audit().log_event(pipeline_stage='mapping', event_type='AUTOMATIC_RECOVERY_REPLY_INVALID',
            status='WARNING', source_id=item['source_id'], candidate_ids=[item['candidate_id']],
            summary='An Agent 5 recovery reply failed validation; retried once with a fresh request.',
            payload={'version': VERSION, 'invalid_replies': invalid, 'valid_reviews': sorted(choices)})
    if not choices:
        return MappingValidationDecision(candidate_id=item['candidate_id'], candidate_type=item['candidate_type'],
            decision=ReviewDecision.REJECT, validated_outcome=MatchOutcome.EXCLUDE,
            failed_gates=['Automatic recovery'], error_codes=[ErrorCode.HUMAN_REVIEW_REQUIRED],
            explanation='Automatic recovery could not obtain a valid Agent 5 review after retries: '
                        + '; '.join(entry['error'] for entry in invalid)[:1500])
    if len(choices) == 1:
        winner = next(iter(choices))
        ballots = [winner]
    elif position(choices['MATCH']) == position(choices['REVIEW']):
        ballots = ['MATCH','REVIEW']
        winner = 'REVIEW'
    else:
        ballots = ['MATCH','REVIEW']
        body = {**item,'controlled_positions':{k:v.model_dump(mode='json') for k,v in choices.items()}}
        reply = agent.structured_call(input_items=build_candidate_context(source_id=item['source_id'],
            candidates=[body],unit_lookup=unit_lookup,task_text=RULES +
            '\nTwo independent Agent 5 reviews disagree. Choose MATCH or REVIEW as the better '
            'source-supported complete decision. Return only the position ID and reason.'),
            output_model=PositionVote,audit_context={'pipeline_stage':'agent_5_mapping_recovery',
                'source_id':item['source_id'],'candidate_ids':[item['candidate_id']],
                'page_ids':item.get('source_unit_ids',[]),'review_number':3})
        winner = reply.selected_position
        ballots.append(winner)
    result = choices[winner]
    if allow_instrument and (ErrorCode.WRONG_INSTRUMENT in result.error_codes or responses[winner].corrected_instrument_type):
        overrides = pipeline.__dict__.setdefault('_mapping_instrument_overrides', {})
        _accept(responses[winner], ticket, {ticket.candidate_id: deepcopy(item)}, {}, overrides, separate_instrument=True,
                lenient=lenient)
    pipeline._audit().log_event(pipeline_stage='mapping',event_type='AUTOMATIC_MAPPING_RECOVERED',
        status='COMPLETE',source_id=item['source_id'],candidate_ids=[item['candidate_id']],
        summary='Recovered a previously unresolved candidate using independent Agent 5 reviews.',
        payload={'version':VERSION,'ballots':ballots,'winner':winner,
                 'positions':{k:v.model_dump(mode='json') for k,v in choices.items()}})
    return result


def position(decision):
    value = decision.model_dump(mode='json') if hasattr(decision, 'model_dump') else decision
    outcome = value.get('validated_outcome', value.get('outcome'))
    return ('EXCLUDE', None, None) if outcome == 'EXCLUDE' else (
        'INCLUDE', value.get('roadmap_action_number'), value.get('second_roadmap_action_number'))


def _from_match(item):
    match = item['initial_match_decision']
    excluded = match['outcome'] == 'EXCLUDE'
    codes = [code for opt in match.get('evaluated_options', []) for code in opt.get('failure_codes', [])]
    return MappingValidationDecision(candidate_id=item['candidate_id'], candidate_type=item['candidate_type'],
        decision='REJECT' if excluded else 'APPROVE', validated_outcome=match['outcome'],
        roadmap_action_number=match.get('roadmap_action_number'),
        second_roadmap_action_number=match.get('second_roadmap_action_number'),
        error_codes=(list(dict.fromkeys(codes)) or [ErrorCode.WRONG_OUTCOME]) if excluded else [],
        explanation=match['explanation'])


def focused_comparisons_enabled(pipeline):
    profile = getattr(getattr(pipeline, 'agent_factory', None), 'profile', None)
    return bool(profile and profile.get('automatic_review_version') == VERSION)


def resolve_conflicts(pipeline, *, source_id, mapping_payload, mapping_validations, unit_lookup, **_):
    """Agent 5 review #1 votes REVIEW; #2 votes independently; #3 only breaks conflict."""
    from policy_mapping_v2.core.agents import ResultValidationAgent
    payload = {item['candidate_id']: item for item in mapping_payload}
    context = pipeline._workflow_context
    focused = focused_comparisons_enabled(pipeline)
    from policy_mapping_v2.matching import recall_balance
    recall = recall_balance.enabled(pipeline)
    def one(first):
        item = deepcopy(payload[first.candidate_id])
        original = _from_match(item)
        if (focused and first.candidate_type == CandidateType.ACTION
                and ErrorCode.WRONG_INSTRUMENT in first.error_codes):
            payload[first.candidate_id].setdefault('roadmap_shortlist_control', {})['instrument_objection'] = True
            if recall_balance.instrument_only_exclusion(first):
                kept = recall_balance.keep_linkage(first, original) if recall else None
                if kept is not None:
                    # Fix 2: the instrument is checked separately and never excludes.
                    pipeline._audit().log_event(pipeline_stage=context.get('workflow_stage', 'mapping'),
                        event_type='INSTRUMENT_ONLY_EXCLUSION_REVERSED', status='NORMALIZED', source_id=source_id,
                        candidate_ids=[first.candidate_id], page_ids=item.get('source_unit_ids', []),
                        summary='Kept the Roadmap linkage; only the instrument label was contested.',
                        payload={'version': recall_balance.VERSION, 'first_validation': first.model_dump(mode='json'),
                                 'final_decision': kept.model_dump(mode='json')})
                    return kept
                if not recall:
                    # A binary ballot cannot repair an instrument or evaluate a
                    # third code. Leave the case to the bounded structured review.
                    return first
        if recall and recall_balance.challenge_eligible(first, original, item):
            # Fix 1: an agreed substantive exclusion gets one independent challenge.
            control = payload[first.candidate_id].setdefault('roadmap_shortlist_control', {})
            return recall_balance.challenge_exclusion(pipeline, item, first, control,
                                                      source_id=source_id, unit_lookup=unit_lookup)
        if position(first) == position(original) and ErrorCode.HUMAN_REVIEW_REQUIRED not in first.error_codes:
            return first
        # An unresolved response is not a valid ballot and must not win by default.
        if ErrorCode.HUMAN_REVIEW_REQUIRED in first.error_codes or (
                first.decision == ReviewDecision.REJECT and first.validated_outcome != MatchOutcome.EXCLUDE):
            recovered = recover_decision(pipeline, {**item,'source_id':source_id}, unit_lookup)
            control = payload[first.candidate_id].get('roadmap_shortlist_control',{})
            control['criteria_evaluated_numbers'] = sorted(set(control.get('criteria_evaluated_numbers',[])) |
                {code for code in (recovered.roadmap_action_number,recovered.second_roadmap_action_number) if code})
            return recovered
        choices = {'MATCH': original, 'REVIEW': first}
        numbers = {row['roadmap_action_number'] for row in item['roadmap_options']}
        for choice in choices.values():
            if choice.roadmap_action_number and choice.roadmap_action_number not in numbers:
                catalog = {row['roadmap_action_number']: row for row in context.get('roadmap_snapshot', [])}
                if choice.roadmap_action_number not in catalog:
                    raise ValueError('Automatic voting cannot select a noncanonical Roadmap Action')
                item['roadmap_options'].append(catalog[choice.roadmap_action_number])
                payload[first.candidate_id]['roadmap_options'].append(catalog[choice.roadmap_action_number])
                numbers.add(choice.roadmap_action_number)
        agent = pipeline._new_agent(ResultValidationAgent, prompt_name='mapping_validation',
            model=pipeline.models.agent_5_model, reasoning_effort=pipeline.models.agent_5_reasoning,
            api_key=pipeline.api_key, audit_logger=pipeline._audit())
        ballots = [{'review': 1, 'selected_position': 'REVIEW', 'explanation': first.explanation}]
        for number in (2, 3):
            context.get('check_cancel', lambda: None)()
            # Previous ballot choices are deliberately absent from independent review input.
            body = {**item, 'independent_review_number': number, 'controlled_positions': {
                key: value.model_dump(mode='json') for key, value in choices.items()}}
            reply = agent.structured_call(input_items=build_candidate_context(source_id=source_id,
                candidates=[body], unit_lookup=unit_lookup,
                task_text=RULES + '\nIndependently choose the better source-supported controlled position. '
                'Return only its ID, MATCH or REVIEW, and a brief reason. Python copies all decision fields. '
                'The IDs are alternatives, not a preferred order. Do not invent a third linkage.'),
                output_model=PositionVote, audit_context={'pipeline_stage': 'agent_5_automatic_arbitration',
                    'source_id': source_id, 'candidate_ids': [first.candidate_id],
                    'page_ids': item.get('source_unit_ids', []), 'review_number': number,
                    'review_policy_version': VERSION})
            ballots.append({'review': number, **reply.model_dump(mode='json')})
            if number == 2 and reply.selected_position == 'REVIEW':
                break
        winner = max(choices, key=lambda key: sum(b['selected_position'] == key for b in ballots))
        result = choices[winner].model_copy(deep=True)
        payload[first.candidate_id].setdefault('roadmap_shortlist_control', {})[
            'automatic_majority_resolved'] = True
        if ErrorCode.NON_VERBATIM_QUOTE in first.error_codes and winner == 'MATCH':
            result.explanation += ' Source-quote discrepancy reviewed automatically; original wording and review reasons retained in the audit.'
        control = payload[first.candidate_id].get('roadmap_shortlist_control', {})
        control['criteria_evaluated_numbers'] = sorted(set(control.get('criteria_evaluated_numbers', [])) |
            {code for code in (result.roadmap_action_number,result.second_roadmap_action_number) if code})
        pipeline._audit().log_event(pipeline_stage=context.get('workflow_stage', 'mapping'),
            event_type='AUTOMATIC_MAPPING_MAJORITY', status='COMPLETE', source_id=source_id,
            candidate_ids=[first.candidate_id], page_ids=item.get('source_unit_ids', []),
            summary='Agent 5 resolved the disagreement automatically by majority.',
            payload={'version': VERSION, 'ballots': ballots, 'winner': winner,
                     'positions': {k:v.model_dump(mode='json') for k,v in choices.items()},
                     'final_decision': result.model_dump(mode='json')})
        return result
    # Existing matching/validation batches already run concurrently. This removes
    # the previously serial tail without nesting tasks on the page scheduler.
    limit = min(16, int(getattr(context.get('page_scheduler'), 'limit', 8)), len(mapping_validations))
    if not mapping_validations:
        return []
    def gated(first):
        # recall-balance-v5: the scope gate sees every final decision, whichever path produced it.
        result = one(first)
        if not recall:
            return result
        return recall_balance.scope_gate(pipeline, result, payload[first.candidate_id], source_id=source_id)
    with ThreadPoolExecutor(max_workers=max(1, limit), thread_name_prefix='mapping-vote') as pool:
        return list(pool.map(gated, mapping_validations))


def settle_mapping(pipeline, mapping):
    """Catch late criteria/shortlist failures as well as invalid arbitration responses."""
    from policy_mapping_v2.core.deterministic_validator import finalize_rows
    from policy_mapping_v2.matching.matching_v28 import DomainCriteria, uses_cross_domain_routing
    pending = [v for v in mapping.mapping_validations if ErrorCode.HUMAN_REVIEW_REQUIRED in v.error_codes]
    if not pending:
        return mapping
    runtime = mapping.extraction.runtime
    candidates = {c.candidate_id:c for c in [*mapping.extraction.actions,*mapping.extraction.targets]}
    profile = getattr(getattr(pipeline, 'agent_factory', None), 'profile', None)
    plan = DomainCriteria(pipeline._workflow_context['roadmap_snapshot'],
                          mechanism_routing=getattr(pipeline, '_mechanism_review', True),
                          cross_domain_routing=uses_cross_domain_routing(profile))
    # Late recovery must receive the same governing evidence as normal matching,
    # including original table relationships and legislative scope/definitions.
    source_context = (pipeline._roadmap_source_context(mapping.extraction)
                      if hasattr(pipeline, '_roadmap_source_context') else {})
    def recover(v):
        candidate = candidates[v.candidate_id]
        evidence = source_context.get(v.candidate_id)
        source_payload = (pipeline._source_context_payload(evidence)
                          if hasattr(pipeline, '_source_context_payload') else
                          {'source_clause_context':evidence} if evidence else {})
        text = ' '.join([wording(candidate), *(
            str(evidence.get(key, '')) for key in ('activity', 'indicator'))]) if evidence else wording(candidate)
        item = {**candidate.model_dump(mode='json'), **source_payload,
            'candidate_type':v.candidate_type.value,
            'roadmap_options':plan.options(candidate_text=text, candidate_domain=candidate.domain.value,
                preferred_action_numbers=evidence.get('comparison_action_numbers', ()) if evidence else ())}
        decision = recover_decision(pipeline, item, runtime.unit_lookup)
        if getattr(pipeline, '_plan_followups', False):
            from policy_mapping_v2.matching.recall_balance import plan_water_scope_gate
            decision = plan_water_scope_gate(pipeline, decision, item, source_id=runtime.record.source_id)
        return decision
    with ThreadPoolExecutor(max_workers=min(8,len(pending))) as pool:
        recovered = {v.candidate_id:v for v in pool.map(recover,pending)}
    from policy_mapping_v2.matching import recall_balance
    if recall_balance.enabled(pipeline):
        recovered = {cid: recall_balance.scope_gate(pipeline, decision, candidates[cid].model_dump(mode='json'),
                                                    source_id=runtime.record.source_id)
                     for cid, decision in recovered.items()}
    mapping.mapping_validations = [recovered.get(v.candidate_id,v) for v in mapping.mapping_validations]
    mapping.action_rows,mapping.target_rows = finalize_rows(country=runtime.record.country,
        actions=mapping.extraction.actions,targets=mapping.extraction.targets,
        action_matches=mapping.action_matches,target_matches=mapping.target_matches,
        mapping_validations=mapping.mapping_validations,roadmap=plan.catalog)
    runtime.record.candidate_adjudication_complete = True
    if runtime.record.failure_reason.startswith('Incomplete Roadmap reviews:'):
        runtime.record.failure_reason = ''
    return mapping


def wording(candidate):
    return getattr(candidate,'policy_action',getattr(candidate,'target_description',''))
