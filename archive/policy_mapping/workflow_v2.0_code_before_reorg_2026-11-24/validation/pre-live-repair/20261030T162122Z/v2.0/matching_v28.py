"""Run-local v2.8 criteria and explicit specific-then-Other coverage.

Legacy shared loaders are never mutated. All comparisons remain model judgments;
Python checks their inventory, source isolation and sequential fallback contract.
"""
from copy import deepcopy
import json
import math
import re
from types import FunctionType, MethodType

from pydantic import BaseModel, ConfigDict, Field
from schemas import ActionMatchDecision, TargetMatchDecision

CONTEXTUAL_PROTOCOL = """Matching Criteria v2.8 operating supplement (takes precedence over older
shortlist-only or isolated-quote restrictions in this profile):
Decide candidate validity before Roadmap alignment. Use only the exact source and
the complete contextual evidence unit supplied by the controller: controlling
headings, programme/initiative labels, merged activity cells, all governed KPI
rows, column headings, units, footnotes and immediately adjacent text. This
context may establish the corresponding outcome or a non-defining actor, scale
or mechanism; distant thematic context cannot manufacture a missing commitment.
Intervention/outcome lists are alternative pathways unless expressly cumulative.
Evaluate every supplied potentially applicable specific Action, then the supplied
domain Other Action only if no specific Action survives. A wrong specific mapping
does not invalidate a valid measure. Other must have its own explicit intervention
or measured target and corresponding sector outcome; it is not an uncertainty bucket.
Never force livestock output into genetics, irrigation expansion into water saving,
or community production into equitable access or small-scale producer rights.
Reconcile PDF and visibly printed page numbers; use the earliest occurrence that
independently supplies the complete evidence. Do not infer periods from the title.
Preserve distinct adopted target-column endpoints even when equal to the baseline.
Do not label an unchanged endpoint an increase. Keep baseline and target units
separate in interpretation and explanations; preserve million/billion multipliers.
A percentage coverage endpoint is not automatically a percentage increment.
Do not reject an operative measure merely because a provisional instrument label
is uncertain: retain its source-supported classification issue for controlled
correction. Retrieve supplied local context before rejecting incomplete evidence.
During extraction, classify the stated delivery mechanism: explicit demonstration,
training and advisory delivery support Capacity building; a stated public spending
or financing commitment is required before assigning Public investment. Use Vision
only for an adopted direction with no more specific mechanism in the evidence.
Do not classify every implementation-table activity as Vision simply because its
source is a strategy. Keep development and promotion distinct when their mechanisms
and governed indicators differ, and separate livestock from fish-sector measures.
This supplement changes matching procedure, not the policy source or source facts.
""".strip()


def enabled(rows):
    return bool(rows) and all(r.get('matching_criteria_version') == '2.8' for r in rows)


def tokens(text):
    text = re.sub(r'\bbio[ -]+fort', 'biofort', text.casefold())
    text = re.sub(r'\bbiofortif\w*', 'biofortification', text)
    return set(re.findall(r'[a-z]{4,}', text))


class DomainCriteria:
    def __init__(self, rows):
        self.rows = deepcopy(rows)
        self.catalog = {r['roadmap_action_number']: r for r in self.rows}
        self.by_domain = {}
        for row in self.rows:
            self.by_domain.setdefault(row['domain'], []).append(row)
        self.terms = {r['roadmap_action_number']: tokens(' '.join([
            r['roadmap_action_in_brief'], *r.get('interventions', []),
            *r.get('required_object', []), *r.get('required_outcomes', [])])) for r in self.rows}
        self.df = {term:sum(term in ts for ts in self.terms.values())
                   for term in set().union(*self.terms.values())}

    def options(self, *, candidate_text, candidate_domain):
        primary = self.by_domain.get(candidate_domain)
        if not primary:
            raise ValueError(f'Unknown candidate domain: {candidate_domain}')
        query = tokens(candidate_text)
        def score(row):
            return sum(math.log((1+len(self.rows))/(1+self.df[t]))+1
                       for t in query & self.terms[row['roadmap_action_number']])
        cross = [r for r in self.rows if r['domain'] != candidate_domain
                 and not r.get('domain_other_action') and score(r)>0]
        cross.sort(key=lambda r:(-score(r),r['roadmap_action_number']))
        # All primary-domain specific Actions are always supplied. Cross-domain
        # retrieval augments them; it cannot truncate away a primary-domain test.
        return deepcopy([r for r in primary if not r.get('domain_other_action')] + cross[:6] +
                        [r for r in primary if r.get('domain_other_action')])


class SpecificTest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    roadmap_action_number: str
    survives: bool
    reason: str = Field(min_length=1, max_length=600)


class ActionReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: ActionMatchDecision
    specific_tests: list[SpecificTest]
    other_test: SpecificTest | None


class TargetReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: TargetMatchDecision
    specific_tests: list[SpecificTest]
    other_test: SpecificTest | None


class DomainActionMatchingOutput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reviews: list[ActionReview]


class DomainTargetMatchingOutput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reviews: list[TargetReview]


def check_review(review, options):
    expected = {r['roadmap_action_number'] for r in options if not r.get('domain_other_action')}
    seen = [t.roadmap_action_number for t in review.specific_tests]
    if set(seen) != expected or len(seen) != len(expected):
        raise ValueError('Specific-Action review omitted, duplicated or invented an assigned Action')
    survivors = {t.roadmap_action_number for t in review.specific_tests if t.survives}
    fallback = {r['roadmap_action_number'] for r in options if r.get('domain_other_action')}
    selected = review.decision.roadmap_action_number
    secondary = getattr(review.decision, 'second_roadmap_action_number', None)
    if survivors:
        if review.other_test is not None or selected not in survivors:
            raise ValueError('Other must not supersede a surviving specific Action')
        if secondary and secondary not in survivors:
            raise ValueError('Secondary linkage was not independently supported')
    else:
        test = review.other_test
        if test is None or test.roadmap_action_number not in fallback:
            raise ValueError('Excluded specific matches require the assigned domain Other test')
        if test.survives != (selected == test.roadmap_action_number):
            raise ValueError('Final linkage disagrees with the explicit Other test')
        if not test.survives and selected is not None:
            raise ValueError('No surviving specific or Other match may be included')
        if secondary:
            raise ValueError('No secondary specific match survived')
    compared = {x.roadmap_action_number for x in review.decision.evaluated_options}
    if not compared <= expected | fallback:
        raise ValueError('Component assessment used criteria outside the assigned inventory')
    if selected and selected not in compared:
        raise ValueError('Selected Action lacks its full component assessment')
    if secondary and secondary not in compared:
        raise ValueError('Secondary Action lacks its full component assessment')


def attach_matcher(agent, rows):
    plan = DomainCriteria(rows)
    target = agent.agent_name == 'target_matching'
    output_model = DomainTargetMatchingOutput if target else DomainActionMatchingOutput

    def match_batch(self, *, source_id, batch, terminology_support):
        payload=[]
        for candidate in batch:
            fields = ('target_description','target','evidence_quote','extraction_explanation') if target else (
                'policy_action','evidence_quote','extraction_explanation')
            text = ' '.join(str(getattr(candidate,k,'')) for k in fields)
            options = plan.options(candidate_text=text,candidate_domain=candidate.domain.value)
            payload.append({'candidate':candidate.model_dump(mode='json'),'roadmap_options':options,
                            'terminology_support':terminology_support.get(candidate.candidate_id)})
        shared={row['roadmap_action_number']:row for item in payload for row in item['roadmap_options']}
        compact=[{key:value for key,value in item.items() if key!='roadmap_options'} |
                 {'roadmap_option_numbers':[r['roadmap_action_number'] for r in item['roadmap_options']]}
                 for item in payload]
        task = (f'Source document isolation key: {source_id}. Review each candidate against ALL assigned '
            'specific Actions. Return one specific_tests entry per supplied specific Action, with an '
            'explicit survives flag and source-grounded reason. This is the complete domain test, not '
            'a three-option shortlist. Specific Actions and outcomes are alternative pathways. '
            'If any specific Action survives, select the strongest and set other_test=null. Otherwise '
            'test the supplied domain Other Action and record other_test, even if Other also fails. '
            'Do not use Other for invalid/background candidates. Final decision retains up to three '
            'detailed component assessments for the strongest options; the compact specific_tests '
            'record proves full coverage. An unresolved numeric or source issue must not be hidden '
            'as Low. Use the complete same-source evidence package supplied after this request. '
            'Return reviews in exactly the candidate order. Each roadmap_option_numbers list references '
            'the shared complete criteria supplied once below; no criteria are omitted by this encoding.\n'+
            json.dumps(compact,ensure_ascii=False)+'\nShared complete Roadmap criteria:\n'+json.dumps(shared,ensure_ascii=False))
        failure=''
        for attempt in range(2):
            output = self.structured_call(input_items=[{'role':'user','content':[{'type':'input_text',
                'text':task+ ('\nCoverage correction required: '+failure if failure else '')}]}],
                output_model=output_model,audit_context={
                    'pipeline_stage':'agent_4_target_matching' if target else 'agent_3_action_matching',
                    'operating_mode':'V28_DOMAIN_SPECIFIC_THEN_OTHER', 'source_id':source_id,
                    'page_ids':sorted({p for c in batch for p in c.source_unit_ids}),
                    'candidate_ids':[c.candidate_id for c in batch], 'state_before':payload})
            try:
                if [r.decision.candidate_id for r in output.reviews] != [c.candidate_id for c in batch]:
                    raise ValueError('Domain matching did not return the exact candidate inventory')
                for review,item in zip(output.reviews,payload):
                    check_review(review,item['roadmap_options'])
                self.audit_logger.log_event(pipeline_stage='roadmap_retrieval',
                    event_type='DOMAIN_SPECIFIC_OTHER_REVIEW',status='PASSED',source_id=source_id,
                    candidate_ids=[c.candidate_id for c in batch],
                    summary='Verified complete assigned specific-Action tests and sequential Other decisions.',
                    payload={'criteria_version':'2.8','review':output.model_dump(mode='json')})
                return [r.decision for r in output.reviews]
            except ValueError as exc:
                failure=str(exc)
                self.audit_logger.log_event(pipeline_stage='roadmap_retrieval',
                    event_type='DOMAIN_REVIEW_INCOMPLETE',status='FAILED',source_id=source_id,
                    summary=failure,payload={'attempt':attempt+1})
        raise ValueError('Domain review remained incomplete after bounded correction: '+failure)
    agent._match_batch = MethodType(match_batch,agent)
    return agent


def bind_profile_methods(pipeline, rows):
    """Bind criteria-dependent production methods to an isolated namespace."""
    from orchestrator import FiveAgentPolicyMappingPipeline
    import deterministic_validator
    plan=DomainCriteria(rows)
    replacements={'roadmap_by_number':lambda:deepcopy(plan.catalog),
                  'retrieve_roadmap_options':plan.options}
    def cloned(function):
        scope={**function.__globals__,**replacements}
        if 'finalize_rows' in scope:
            original=deterministic_validator.finalize_rows
            scope['finalize_rows']=FunctionType(original.__code__,
                {**original.__globals__,**replacements},original.__name__,original.__defaults__,original.__closure__)
            scope['finalize_rows'].__kwdefaults__=original.__kwdefaults__
        result=FunctionType(function.__code__,scope,function.__name__,function.__defaults__,function.__closure__)
        result.__kwdefaults__=function.__kwdefaults__
        return result
    for name,function in FiveAgentPolicyMappingPipeline.__dict__.items():
        if callable(function) and hasattr(function,'__code__') and (
                {'roadmap_by_number','retrieve_roadmap_options'} & set(function.__code__.co_names)):
            setattr(pipeline,name,MethodType(cloned(function),pipeline))
