"""Run-local v2.8 criteria and explicit specific-then-Other coverage.

Legacy shared loaders are never mutated. All comparisons remain model judgments;
Python checks their inventory, source isolation and sequential fallback contract.
"""
from collections import Counter
from copy import deepcopy
from functools import lru_cache
import json
import math
import re
from types import FunctionType, MethodType
from typing import ClassVar, Literal
from pydantic import create_model
from policy_mapping_v2.workflow.errors import IncompleteProviderResponse, MatchingTransportFailure
from policy_mapping_v2.workflow.storage import digest

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from policy_mapping_v2.core.schemas import (
    ActionMatchDecision,
    MatchOutcome,
    SecondaryActionMatchDecision,
    action_decision_model,
    RoadmapOptionAssessment,
    TargetMatchDecision,
)

CONTEXTUAL_PROTOCOL = """Matching Criteria v2.8 operating supplement (takes precedence over older
shortlist-only or isolated-quote restrictions in this profile):
Decide candidate validity before Roadmap alignment. Use only the exact source and
the complete contextual evidence unit supplied by the controller: controlling
headings, programme/initiative labels, merged activity cells, all governed KPI
rows, column headings, units, footnotes and immediately adjacent text. This
context may establish the corresponding outcome or a non-defining actor, scale
or mechanism; distant thematic context cannot manufacture a missing commitment.
Intervention/outcome lists are alternative pathways unless expressly cumulative.
The initial candidate domain is a retrieval hint, not a restriction on the final
linkage. Evaluate every supplied potentially applicable specific Action, then all
supplied domain Other alternatives only if no specific Action survives. Compare
the intervention and beneficiary rights, data or resource object rather than
choosing Other merely because it shares the document's sector. A wrong specific mapping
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


# These cues only open criteria for model assessment; they never assign a domain
# or establish a policy match. Generic "board", "access" and "sector" do not route.
_DOMAIN_CUES = {
    'Data': (('databas', 'statistic', 'repositor', 'traceab', 'information', 'dataset',
              'register', 'registr', 'monitoring', 'reporting', 'measurement'),
             ('data system', 'data collection', 'data access', 'producer data')),
    'Inclusive Policies': (('represent', 'participat', 'stakehold', 'gender', 'equit',
                           'inclus', 'disabilit', 'rights', 'ownership', 'intellectual',
                           'insurance', 'credit', 'financ', 'scholarship'),
                          ('equal opportunit', 'public participation', 'policy coherence',
                           'national and county', 'national–county', 'national-county')),
    'Soil and Water': (('water', 'soil', 'land', 'rangeland', 'pasture', 'irrigat',
                       'watershed', 'basin', 'drainage', 'erosion'), ()),
    'Livestock': (('livestock', 'veterin', 'animal', 'breeding', 'germplasm',
                   'ruminant', 'poultry', 'cattle', 'pastoral'), ()),
    'Crops': (('crop', 'horticultur', 'seed', 'agronom', 'fertiliz', 'pesticid',
               'cultivar', 'tillage'), ()),
    'Fisheries and Aquaculture': (('fisher', 'fish', 'aquacultur', 'maricultur'), ()),
    'Enabling Healthy Diets for All': (('diet', 'nutriti', 'fortifi'),
        ('food safety', 'food of animal origin', 'foods of animal origin', 'consumer protection')),
    'Forests and Wetlands': (('forest', 'wetland', 'mangrove', 'peat', 'afforest', 'deforest'), ()),
    'Food Loss and Waste': (('foodloss', 'foodwaste', 'postharvest'),
        ('food loss', 'food waste', 'post-harvest', 'cold storage', 'cold chain')),
    'Clean Energy': (('renewab', 'solar', 'biogas', 'electrif', 'hydrogen', 'refrigerant'),
        ('clean energy', 'energy efficiency', 'wind power')),
}


def _routing_score(domain, text, query):
    stems, phrases = _DOMAIN_CUES.get(domain, ((), ()))
    return sum(any(word.startswith(stem) for word in query) for stem in stems) + 3 * sum(
        phrase in text for phrase in phrases)


ROUTING_VERSION = 3
CROSS_DOMAIN_ROUTING_VERSION = 4
MECHANISM_REVIEW = """Compare each plausible Roadmap code using the operative mechanism, explicit object,
beneficiaries and qualifying outcome. A source-backed mechanism can enable an outcome without a
realized result. Use governing provisions that actually apply to the duty. Shared sector names,
corporate powers and unrelated sibling duties cannot establish a match. Decide instrument type
separately, using explicit financing evidence for Public investment.
For 1C, test explicit animal-disease quarantine, disease-free-zone implementation and movement
control directed at animal disease as direct animal-health pathways. A named disease, generic
movement or standards alone cannot establish that pathway. Compare programme planning and
intergovernmental coordination under their governance pathways, separately from delivery, surveillance,
quarantine and advice to producers. A concrete veterinary vaccine production, distribution or reserve
duty can support access and preparedness; infer neither doses delivered nor coverage. Research inputs
used to manufacture vaccines do not establish production or distribution of finished vaccines. Test food-safety services
for human-consumed animal products against 4K's consumer-protection pathway. Facility
construction alone cannot establish service delivery. Distinguish livestock genetics from
institution-building, practical feed efficiency from alternative proteins and input-quality
regulation from implied feed production. Test concrete standards enforcement, extension,
and value-chain services against their documented purpose before using Livestock Other.
Across sectors distinguish what changes: evidence systems versus the activity measured;
fishery access rights versus social protection or generic governance; crop nutrient-use
efficiency versus upstream fertilizer energy; stewardship of soil, water or pasture versus
forest or wetland protection; actual loss prevention versus added storage capacity; energy
source changes versus actual energy savings. Compare irrigation energy with both water and
energy pathways. Keep consumer nutrition labels separate from input labels and low-carbon
producer certification. Test an input licence with the actual conditions it enforces and feed labels with
the approved-feed protections they implement. Keep licence paperwork and ordinary administrative powers
out unless they add a qualifying mechanism. Distinguish 0L sector information collection, publication or
public access from routine bookkeeping, accounting and agency reporting. Formal science advice, producer
rights and reserved stakeholder seats need their distinct governance comparisons. Treat a list of named
constituencies on one body under the same appointment mechanism as one representation measure rather
than rejecting it as composite. Keep separate appointment safeguards and separate producer rights distinct.
For the proposed duty to produce or distribute germplasm, use a verified breeding or conservation mandate
when it actually governs the intervention. Assess source-backed access, standards, compliance testing,
extension, prices, processing and specialist support along the regulated value chain against their actual
purposes. Where a real mechanism enables a qualifying outcome, implementation or measured impact is not
a prerequisite to map a proposal. A passing specific Action takes precedence over
any domain Other; show the supported outcome and why each viable competing route loses.
For a target, test the measured variable, object, population, scope, unit and period of its
governed KPI. A related implementation activity cannot change what the target measures.
Distinguish a capacity or output count from coverage, adoption, efficiency or impact. Keep
levels, percentage-point changes and relative reductions distinct. Preserve a stated
denominator and direction. Do not use a baseline, subtotal, eligibility threshold, expiry or
statutory procedure as a target. A secondary linkage needs an independently supported specific
pathway for the same KPI and cannot rely on another indicator."""


def uses_cross_domain_routing(profile):
    return profile is None or profile.get('matching_routing_version', 2) >= CROSS_DOMAIN_ROUTING_VERSION


# Paired source terms add comparisons only. They are not classification rules
# and do not replace the frozen component tests or eligibility checks.
_CROSS_DOMAIN_PATHWAYS = tuple((code, tuple(re.compile(term) for term in terms)) for code, terms in (
    ('1C', (
        r'\b(?:animal|livestock|veterinary|disease[ -]free zones?)\b',
        r'\b(?:quarantine|disease[ -]free zones?)\b',
        r'\b(?:disease|infection|animal health)\b',
    )),
    ('1C', (
        r'\b(?:animal|livestock)\b', r'\b(?:disease|infection)\b',
        r'\b(?:m\s*o\s*v\s*e\s*m\s*e\s*n\s*ts?|transport)\b',
        r'\b(?:control\w*|restrict\w*)\b',
    )),
    ('4K', (
        r'\b(?:food[ -]safety|safety of foods?|safe meat)\b',
        r'\b(?:abattoirs?|slaughterhouses?|foods? of animal origin|animal[ -]source foods?|consumers?)\b',
        r'\b(?:services?|protect\w*|inspec\w*|test\w*|controls?)\b',
    )),
    ('0F', (
        r'\bsex[ -]disaggregated\b', r'\b(?:data|statistics|report\w*)\b',
    )),
    ('0K', (
        r'\b(?:producer|farmer|fisher|forester)[ -]generated data\b',
        r'\b(?:privacy|consent|ownership|rights?|access|control)\b',
    )),
    ('1B', (
        r'\b(?:livestock|animal feed|feeding|feed)\b',
        r'\b(?:feed[ -]use efficiency|feed efficiency|feed conversion|precision feeding)\b',
    )),
    ('1D', (
        r'\b(?:animal feed|livestock feed|feed proteins?)\b',
        r'\b(?:alternative|novel|new|insect[ -]based|algal)\b', r'\bproteins?\b',
    )),
    ('2E', (
        r'\b(?:fishers?|fishing|aquaculture)\b', r'\b(?:equitable|customary|secure)\b',
        r'\b(?:access|tenure|rights?)\b',
    )),
    ('2D', (
        r'\b(?:fishers?|fish workers?)\b',
        r'\b(?:social protection|social insurance|occupational safety|worker protection)\b',
    )),
    ('3D', (
        r'\b(?:fertili[sz]\w*|crop nutrients?)\b',
        r'\b(?:nutrient[ -]use efficiency|fertili[sz]er[ -](?:use|application) efficiency|precision fertilization)\b',
    )),
    ('4C', (
        r'\b(?:consumers?|point of purchase|retail)\b', r'\blabell?\w*\b',
        r'\b(?:nutrient composition|nutrition(?:al)? information|environmental claims?)\b',
    )),
    ('5H', (
        r'\b(?:forests?|wetlands?|forest[ -]dependent)\b',
        r'\b(?:customary rights?|tenure rights?|resource[ -]use rights?|secure access)\b',
    )),
    ('5L', (
        r'\b(?:agroforestry|silvopastur\w*|sylvopastur\w*|paludiculture)\b',
        r'\b(?:forest|wetland|landscape)\b', r'\b(?:restor\w*|rehabilitat\w*)\b',
    )),
    ('6G', (
        r'\birrigat\w*\b', r'\b(?:water sav\w*|water[ -]use efficiency|water productivity)\b',
    )),
    ('6J', (
        r'\birrigat\w*\b', r'\b(?:pumps?|pumping|energy)\b',
        r'\b(?:solar|renewable energy|clean energy)\b',
    )),
    ('7A', (
        r'\b(?:food loss|post[ -]harvest loss|spoilage)\b',
        r'\b(?:storage|cold chain|preservation|refrigerat\w*)\b',
    )),
    ('7I', (
        r'\b(?:food waste|food scraps?|food loss)\b',
        r'\b(?:valoris\w*|valoriz\w*|compost\w*|reuse|circular)\b',
    )),
    ('8K', (
        r'\b(?:livestock|animal manure|dairy farms?)\b',
        r'\b(?:methane capture|capture methane|biogas|anaerobic digestion)\b',
    )),
    ('8P', (
        r'\bfertili[sz]er\b', r'\b(?:produc\w*|manufactur\w*)\b',
        r'\b(?:energy|emissions|low[ -]carbon)\b',
    )),
    ('9O', (
        r'\b(?:reserved seats?|statutory representation|representatives?)\b',
        r'\b(?:producers?|farmers?|fishers?|pastoralists?)\b',
        r'\b(?:board|council|committee|governance)\b',
    )),
))


def cross_domain_options(text):
    """Return explicit version 4 comparisons in deterministic order."""
    normalized = ' '.join(text.casefold().split())
    return tuple(dict.fromkeys(code for code, terms in _CROSS_DOMAIN_PATHWAYS
                              if all(term.search(normalized) for term in terms)))


def mechanism_options(text):
    """Small retrieval hints from explicit wording, without judging any match."""
    text = ' '.join(text.casefold().split())
    options = []
    if ((re.search(r'\badvis\w*\b.{0,80}\b(?:governments?|cabinet secretary|minister|ministry)\b', text)
            and re.search(r'\b(?:research|scien\w*)\b', text) and 'policy' in text)
            or (re.search(r'\b(?:direct|set|determine)\b.{0,35}\b(?:strategic )?research and policy\b', text)
                and re.search(r'\bprioriti[sz]\w*\b.{0,35}\bresearch agenda\b', text))):
        options.append('9N')
    if (re.search(r'\b(?:recognis\w*|recogniz\w*)\b.{0,45}\bcreators? of breeds\b', text)
            or (re.search(r'\bcustodian\w*\b.{0,35}\bgenetic resources\b', text)
                and re.search(r'\b(?:rights?|recognition)\b', text))
            or (re.search(r'\b(?:rights?|own\w*|protect\w*)\b', text) and 'intellectual property' in text
                and re.search(r'\b(?:farmers?|producers?|breeders?|breeding activities)\b', text))
            or (re.search(r'\bco[ -]?ordinat\w*\b', text)
                and re.search(r'\bnational\b.{0,28}\bcount(?:y|ies)\b', text))):
        options.append('9O')
    if (re.search(r'\b(?:rangelands?|pastures?|watersheds?)\b', text)
            and re.search(r'\b(?:conserv\w*|restor\w*|stewardship|sustainable (?:use|management))\b', text)):
        options.append('6O')
    return tuple(options)


class DomainCriteria:
    def __init__(self, rows, *, mechanism_routing=True, cross_domain_routing=True):
        from policy_mapping_v2.matching import recall_balance
        self.mechanism_routing = mechanism_routing
        self.cross_domain_routing = mechanism_routing and cross_domain_routing
        self.rows = deepcopy(rows)
        # Recall-balance routing follows the frozen criteria, so older snapshots route as before.
        self.recall = mechanism_routing and recall_balance.calibrated(self.rows)
        self.catalog = {r['roadmap_action_number']: r for r in self.rows}
        self.by_domain = {}
        for row in self.rows:
            self.by_domain.setdefault(row['domain'], []).append(row)
        self.terms = {r['roadmap_action_number']: tokens(' '.join([
            r['roadmap_action_in_brief'], *r.get('interventions', []),
            *r.get('required_object', []), *r.get('required_outcomes', [])])) for r in self.rows}
        self.df = Counter(term for terms in self.terms.values() for term in terms)

    def options(self, *, candidate_text, candidate_domain, preferred_action_numbers=()):
        from policy_mapping_v2.matching import recall_balance
        primary = self.by_domain.get(candidate_domain)
        if not primary:
            raise ValueError(f'Unknown candidate domain: {candidate_domain}')
        if self.mechanism_routing:
            preferred_action_numbers = tuple(dict.fromkeys((
                *preferred_action_numbers, *mechanism_options(candidate_text),
                *(cross_domain_options(candidate_text) if self.cross_domain_routing else ()),
                *(recall_balance.recall_routes(candidate_text) if self.recall else ()),
            )))
        query = tokens(candidate_text)
        def score(row):
            return sum(math.log((1+len(self.rows))/(1+self.df[t]))+1
                       for t in sorted(query & self.terms[row['roadmap_action_number']]))
        cross = [(score(r), r) for r in self.rows if r['domain'] != candidate_domain
                 and not r.get('domain_other_action')]
        cross = sorted(((weight, r) for weight, r in cross
                        if weight > 0 or r['roadmap_action_number'] in preferred_action_numbers),
                       key=lambda entry: (entry[1]['roadmap_action_number'] not in preferred_action_numbers,
                                          -entry[0], entry[1]['roadmap_action_number']))
        text = ' '.join(candidate_text.casefold().split())
        preferred_domains = {self.catalog[n]['domain'] for n in preferred_action_numbers
                             if n in self.catalog and self.catalog[n]['domain'] != candidate_domain}
        cross_domains = []
        for domain, domain_rows in self.by_domain.items():
            if domain == candidate_domain:
                continue
            cue = _routing_score(domain, text, query) + (recall_balance.sector_cue(domain, text) if self.recall else 0)
            if cue or domain in preferred_domains:
                cross_domains.append((domain not in preferred_domains, -cue,
                    -max((score(r) for r in domain_rows if r.get('domain_other_action')), default=0), domain))
        # Bound cost while opening the best two intervention domains. Each opened
        # Other includes its entire specific family, so it cannot hide a stronger
        # specific merely because the candidate was initially labelled Livestock.
        routed_domains = [item[-1] for item in sorted(cross_domains)[:3 if self.recall else 2]]
        specifics = [r for r in primary if not r.get('domain_other_action')]
        specifics += [r for _, r in cross[:6]]
        specifics += [r for domain in routed_domains for r in self.by_domain[domain]
                      if not r.get('domain_other_action')]
        fallbacks = [r for domain in routed_domains for r in self.by_domain[domain]
                     if r.get('domain_other_action')]
        # Keep primary Other last for legacy display/receipt ordering.
        fallbacks += [r for r in primary if r.get('domain_other_action')]
        unique = {r['roadmap_action_number']: r for r in [*specifics, *fallbacks]}
        return deepcopy(list(unique.values()))


class SpecificTest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    roadmap_action_number: str
    survives: bool
    reason: str = Field(min_length=1, max_length=600)


class ActionReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: ActionMatchDecision
    specific_tests: list[SpecificTest]
    other_test: SpecificTest | None = None
    other_tests: list[SpecificTest] = Field(default_factory=list)


class TargetReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: TargetMatchDecision
    specific_tests: list[SpecificTest]
    other_test: SpecificTest | None = None
    other_tests: list[SpecificTest] = Field(default_factory=list)


class DomainActionMatchingOutput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reviews: list[ActionReview]


class DomainTargetMatchingOutput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reviews: list[TargetReview]


class UnresolvedActionMatch(ActionMatchDecision):
    match_review_unresolved: ClassVar[bool] = True


class UnresolvedTargetMatch(TargetMatchDecision):
    match_review_unresolved: ClassVar[bool] = True


class MissingComponentAssessment(ValueError):
    def __init__(self, numbers):
        self.numbers = tuple(numbers)
        super().__init__("Missing full component assessment for " + ", ".join(self.numbers))


def check_review(review, options, *, check_components=True, allow_other_secondary=False, expected_candidate_id=None):
    if expected_candidate_id is not None and review.decision.candidate_id != expected_candidate_id:
        raise ValueError(f'Review returned candidate_id {review.decision.candidate_id!r} instead of {expected_candidate_id!r}')
    expected = {r['roadmap_action_number'] for r in options if not r.get('domain_other_action')}
    seen = [t.roadmap_action_number for t in review.specific_tests]
    if set(seen) != expected or len(seen) != len(expected):
        raise ValueError('Specific-Action review omitted, duplicated or invented an assigned Action')
    survivors = {t.roadmap_action_number for t in review.specific_tests if t.survives}
    fallback = {r['roadmap_action_number'] for r in options if r.get('domain_other_action')}
    selected = review.decision.roadmap_action_number
    secondary = getattr(review.decision, 'second_roadmap_action_number', None)
    if secondary and secondary == selected:
        raise ValueError('Secondary linkage must differ from the primary Action')
    other_tests = list(review.other_tests)
    if review.other_test is not None:
        if other_tests:
            raise ValueError('Legacy and multi-Other tests cannot be combined')
        other_tests = [review.other_test]
    if survivors:
        if other_tests or selected not in survivors:
            raise ValueError('Other must not supersede a surviving specific Action')
        if secondary and secondary not in survivors:
            raise ValueError('Secondary linkage was not independently supported')
    else:
        seen_other = [t.roadmap_action_number for t in other_tests]
        if set(seen_other) != fallback or len(seen_other) != len(fallback):
            raise ValueError('Excluded specific matches require every assigned domain Other test')
        other_survivors = {t.roadmap_action_number for t in other_tests if t.survives}
        if other_survivors and selected not in other_survivors:
            raise ValueError('Final linkage disagrees with the explicit Other tests')
        if not other_survivors and selected is not None:
            raise ValueError('No surviving specific or Other match may be included')
        if secondary:
            if not allow_other_secondary:
                raise ValueError('No secondary specific match survived')
            if secondary not in other_survivors:
                raise ValueError('Secondary linkage was not independently supported')
    compared = {x.roadmap_action_number for x in review.decision.evaluated_options}
    if not compared <= expected | fallback:
        raise ValueError('Component assessment used criteria outside the assigned inventory')
    missing = [number for number in (selected, secondary) if number and number not in compared]
    if check_components and missing:
        raise MissingComponentAssessment(missing)
    return missing


def _model_fields(model, *, excluding=()):
    return {name: (field.annotation, deepcopy(field)) for name, field in model.model_fields.items()
            if name not in excluding}


ComponentJudgment = create_model("RoadmapComponentJudgment", __config__=ConfigDict(extra="forbid"),
    **_model_fields(RoadmapOptionAssessment, excluding={"roadmap_action_number"}))


class RejectedSpecificTest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    survives: Literal[False]
    reason: str = Field(min_length=1, max_length=600)


class SupportedSpecificTest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    survives: Literal[True]
    reason: str = Field(min_length=1, max_length=600)
    component_assessment: ComponentJudgment


def assessment_repair_model(candidate_id, numbers):
    suffix = digest([candidate_id, list(numbers)])[:12]
    assessments = create_model("RequiredAssessments_" + suffix,
        __config__=ConfigDict(extra="forbid", populate_by_name=True),
        **{"rm_" + number: (ComponentJudgment, Field(alias=number)) for number in numbers})
    return create_model("MatchingAssessmentRepair_" + suffix, __config__=ConfigDict(extra="forbid"),
        candidate_id=(Literal[candidate_id], ...), assessments=(assessments, ...))


def complete_assessments(review, response, options):
    missing = check_review(review, options, check_components=False)
    assessments = response.assessments.model_dump(by_alias=True)
    if response.candidate_id != review.decision.candidate_id or set(assessments) != set(missing):
        raise ValueError("Focused assessment response has different candidate or Action ownership")
    details = [RoadmapOptionAssessment(roadmap_action_number=number, **assessments[number]) for number in missing]
    if any(not (item.object_match and item.outcome_match and item.mandatory_qualifiers_match)
           or item.disqualifier_triggered for item in details):
        raise ValueError("Focused assessment contradicts a saved supported linkage")
    # The three-slot canonical comparison always retains both selected links.
    selected = [review.decision.roadmap_action_number, getattr(review.decision, "second_roadmap_action_number", None)]
    by_number = {item.roadmap_action_number: item for item in [*details, *review.decision.evaluated_options]}
    order = dict.fromkeys([*selected, *by_number])
    comparison = [by_number[number] for number in order if number in by_number][:3]
    decision = review.decision.model_copy(update={"evaluated_options": comparison})
    completed = review.model_copy(update={"decision": decision})
    check_review(completed, options)
    return completed


GENERIC_REVISION = 8


def single_review_model(candidate_id, options, target=False, *, revision=4):
    """Build the current response schema or reparse an older saved receipt.

    Revision 8 (prompt-cache-v1) is one fixed schema for every candidate and option
    set; ``check_review`` enforces the assigned inventory in Python instead.
    """
    specific = tuple(r['roadmap_action_number'] for r in options if not r.get('domain_other_action'))
    fallback = tuple(r['roadmap_action_number'] for r in options if r.get('domain_other_action'))
    if revision >= GENERIC_REVISION:
        if not fallback or len(set(specific+fallback)) != len(specific+fallback):
            raise ValueError('A review requires unique specifics and domain Other alternatives')
        return _generic_review_model(target)
    key_id = "" if revision >= 7 else candidate_id
    return _single_review_model(key_id, specific, fallback, target, revision)


@lru_cache(maxsize=2)
def _generic_review_model(target):
    base = TargetMatchDecision if target else SecondaryActionMatchDecision
    test = create_model('OptionTest_g8', __config__=ConfigDict(extra='forbid'),
        roadmap_action_number=(str, Field(min_length=1)), survives=(bool, ...),
        reason=(str, Field(min_length=1, max_length=600)),
        component_assessment=(ComponentJudgment | None, ...))
    other = create_model('OtherOptionTest_g8', __config__=ConfigDict(extra='forbid'),
        roadmap_action_number=(str, Field(min_length=1)), survives=(bool, ...),
        reason=(str, Field(min_length=1, max_length=600)),
        component_assessment=(ComponentJudgment, ...))
    decision = create_model('CandidateDecision_g8', __config__=ConfigDict(extra='forbid', populate_by_name=True),
        **_model_fields(base, excluding={'evaluated_options'}))
    return create_model(('SingleTargetMatching_' if target else 'SingleActionMatching_') + 'g8',
        __config__=ConfigDict(extra='forbid'), decision=(decision, ...),
        specific_tests=(list[test], ...), other_tests=(list[other] | None, ...))


def _keyed_tests(tests):
    keyed = {}
    for test in tests or []:
        value = test.model_dump()
        number = value.pop('roadmap_action_number')
        if number in keyed:
            raise ValueError('Review assessed the same Roadmap Action more than once')
        if value.get('component_assessment') is None:
            if value['survives']:
                raise ValueError('A surviving option lacks its component assessment')
            value.pop('component_assessment', None)
        keyed[number] = value
    return keyed


@lru_cache(maxsize=128)
def _single_review_model(candidate_id, specific, fallback, target, revision):
    if not fallback or len(set(specific+fallback))!=len(specific+fallback):
        raise ValueError('A review requires unique specifics and domain Other alternatives')
    if revision < 6 and len(fallback) != 1:
        raise ValueError('Legacy matching schemas require exactly one domain Other')
    identity = ([specific, fallback, target, f"other-assessment-v{revision}"]
                if revision >= 7 else
                [candidate_id, specific, fallback, target] if revision == 2 else
                [candidate_id, specific, fallback, target, f"other-assessment-v{revision}"])
    suffix = digest(identity)[:12]
    class TestResult(BaseModel):
        model_config=ConfigDict(extra='forbid')
        survives: bool
        reason: str=Field(min_length=1,max_length=600)
    test_type = SupportedSpecificTest | RejectedSpecificTest if revision >= 5 else TestResult
    required=create_model('RequiredSpecificTests_'+suffix,
        __config__=ConfigDict(extra='forbid',populate_by_name=True),
        **{'rm_'+n:(test_type,Field(alias=n)) for n in specific})
    detail=create_model('SuppliedComponentAssessment_'+suffix,
        __base__=RoadmapOptionAssessment,
        roadmap_action_number=(Literal[tuple(specific if revision >= 4 else specific+fallback)],...))
    base=TargetMatchDecision if target else (SecondaryActionMatchDecision if revision >= 7 else ActionMatchDecision)
    fields={'candidate_id':((str, Field(min_length=1)) if revision >= 7 else (Literal[candidate_id],...)),
        'roadmap_action_number':(Literal[tuple(specific+fallback)]|None,
            Field(default=None,alias='selected_Roadmap_Action_number')),
        'evaluated_options':(list[detail],Field(min_length=1,max_length=3,alias='candidate_comparison'))}
    if revision >= 7:
        fields['second_roadmap_action_number']=(Literal[tuple(specific+fallback)]|None,
            Field(default=None,alias='second_Roadmap_Action_linkage'))
    elif target:
        fields['second_roadmap_action_number']=(Literal[tuple(specific)]|None,
            Field(default=None,alias='second_Roadmap_Action_linkage'))
    if revision >= 5:
        decision = create_model('CandidateDecision_' + suffix,
            __config__=ConfigDict(extra="forbid", populate_by_name=True),
            **{**_model_fields(base, excluding={"evaluated_options"}),
               **{key: value for key, value in fields.items() if key != "evaluated_options"}})
        if revision >= 6:
            judgment = create_model('OtherOptionJudgment_' + suffix,
                __config__=ConfigDict(extra='forbid'), survives=(bool,...),
                reason=(str,Field(min_length=1,max_length=600)),
                component_assessment=(ComponentJudgment,...))
            others = create_model('RequiredOtherTests_' + suffix,
                __config__=ConfigDict(extra='forbid',populate_by_name=True),
                **{'rm_'+number:(judgment,Field(alias=number)) for number in fallback})
            return create_model(('SingleTargetMatching_' if target else 'SingleActionMatching_')+suffix,
                __config__=ConfigDict(extra='forbid'),decision=(decision,...),
                specific_tests=(required,...),other_tests=(others|None,...))
        other = create_model('AssignedOtherTest_' + suffix, __base__=SpecificTest,
            roadmap_action_number=(Literal[fallback[0]], ...), component_assessment=(ComponentJudgment, ...))
        return create_model(('SingleTargetMatching_' if target else 'SingleActionMatching_')+suffix,
            __config__=ConfigDict(extra='forbid'),decision=(decision,...),
            specific_tests=(required,...),other_test=(other|None,...))
    decision=create_model('CandidateDecision_'+suffix,__base__=base,**fields)
    other = create_model('AssignedOtherTest_'+suffix, __base__=SpecificTest,
                         roadmap_action_number=(Literal[fallback[0]], ...))
    if revision >= 3:
        other_detail = create_model('OtherComponentAssessment_'+suffix, __base__=detail,
                                    roadmap_action_number=(Literal[fallback[0]], ...))
        passed = create_model('SupportedOtherTest_'+suffix, __base__=other,
                              survives=(Literal[True], ...), component_assessment=(other_detail, ...))
        rejected = create_model('RejectedOtherTest_'+suffix, __base__=other, survives=(Literal[False], ...))
        other = passed | rejected
    return create_model(('SingleTargetMatching_' if target else 'SingleActionMatching_')+suffix,
        __config__=ConfigDict(extra='forbid'),decision=(decision,...),
        specific_tests=(required,...),other_test=(other|None,...))


def as_review(output, target=False):
    if isinstance(getattr(output, 'specific_tests', None), list):
        # Revision 8: list-shaped tests keyed here; inventory is checked by check_review.
        return _keyed_review(output.decision, _keyed_tests(output.specific_tests),
                             _keyed_tests(output.other_tests), target)
    values=output.specific_tests.model_dump(by_alias=True)
    cls=TargetReview if target else ActionReview
    decision = output.decision
    if hasattr(output, 'other_tests'):
        others = output.other_tests.model_dump(by_alias=True) if output.other_tests is not None else {}
        return _keyed_review(decision, values, others, target)
    return _legacy_review(output, values, decision, cls, target)


def _keyed_review(decision, values, others, target):
    cls = TargetReview if target else ActionReview
    for value in [*values.values(), *others.values()]:
        if value['survives']:
            part = value['component_assessment']
            if not (part['object_match'] and part['outcome_match'] and part['mandatory_qualifiers_match']) or part['disqualifier_triggered']:
                raise ValueError('Supported option contradicts its required component assessment')
    details = {number: RoadmapOptionAssessment(roadmap_action_number=number, **value['component_assessment'])
               for number, value in values.items() if value['survives']}
    details.update({number: RoadmapOptionAssessment(roadmap_action_number=number, **value['component_assessment'])
                    for number, value in others.items()})
    selected = (decision.roadmap_action_number, getattr(decision,'second_roadmap_action_number',None))
    order = dict.fromkeys([*selected,*details])
    dumped = decision.model_dump()
    base = TargetMatchDecision if target else action_decision_model(dumped)
    decision = base.model_validate({**dumped,
        'evaluated_options':[details[n]for n in order if n in details][:3]})
    return cls(decision=decision,
        specific_tests=[SpecificTest(roadmap_action_number=n,survives=v['survives'],reason=v['reason'])for n,v in values.items()],
        other_tests=[SpecificTest(roadmap_action_number=n,survives=v['survives'],reason=v['reason'])for n,v in others.items()])


def _legacy_review(output, values, decision, cls, target):
    other = output.other_test
    if not hasattr(decision, "evaluated_options"):
        details = {number: RoadmapOptionAssessment(roadmap_action_number=number, **value["component_assessment"])
                   for number, value in values.items() if value["survives"]}
        if other is not None:
            details[other.roadmap_action_number] = RoadmapOptionAssessment(
                roadmap_action_number=other.roadmap_action_number, **other.component_assessment.model_dump())
        selected = (decision.roadmap_action_number, getattr(decision, "second_roadmap_action_number", None))
        order = list(dict.fromkeys([*selected, *details]))
        dumped = decision.model_dump()
        base = TargetMatchDecision if target else action_decision_model(dumped)
        decision = base.model_validate({**dumped,
            "evaluated_options": [details[number] for number in order if number in details][:3]})
        return cls(decision=decision, specific_tests=[SpecificTest(roadmap_action_number=number,
            survives=value["survives"], reason=value["reason"]) for number, value in values.items()],
            other_test=SpecificTest.model_validate(other.model_dump(exclude={"component_assessment"})) if other else None)
    if (detail := getattr(other, 'component_assessment', None)) is not None:
        comparisons = decision.evaluated_options
        duplicates = [item for item in comparisons if item.roadmap_action_number == detail.roadmap_action_number]
        # Older receipts may repeat the same structured judgment in different prose.
        if any(item.model_dump(exclude={'assessment'}) != detail.model_dump(exclude={'assessment'})
               for item in duplicates):
            raise ValueError('Other component judgments disagree with the duplicate comparison')
        comparisons = [detail, *[item for item in comparisons
                                  if item.roadmap_action_number != detail.roadmap_action_number][:2]]
        decision = decision.model_copy(update={'evaluated_options': comparisons})
        other = SpecificTest(roadmap_action_number=other.roadmap_action_number,
                             survives=other.survives, reason=other.reason)
    return cls(decision=decision,
        specific_tests=[SpecificTest(roadmap_action_number=n,**value) for n,value in values.items()],
        other_test=other)


def attach_matcher(agent, rows, *, factory=None):
    profile = getattr(factory, 'profile', None)
    mechanism_routing = profile is None or profile.get('matching_routing_version', 2) >= ROUTING_VERSION
    routing = {'mechanism_routing': mechanism_routing,
               'cross_domain_routing': uses_cross_domain_routing(profile)}
    target=agent.agent_name=='target_matching'
    agent.workflow_batch_size=1
    if factory is not None:
        from policy_mapping_v2.matching.matching_checkpoints import MatchingCheckpoints
        with factory._lock:
            if not hasattr(factory, 'matching_criteria_plan'):
                factory.matching_criteria_plan = DomainCriteria(rows, **routing)
            plan = factory.matching_criteria_plan
            if not hasattr(factory,'matching_checkpoints'):
                factory.matching_checkpoints=MatchingCheckpoints(factory)
            checkpoint=factory.matching_checkpoints
    else:
        plan = DomainCriteria(rows, **routing)
        checkpoint=None

    def repair(candidate, options, source_id, payload, prior):
        review, original = prior
        missing = check_review(review, options, check_components=False)
        requested = {**payload,
            "roadmap_options": [item for item in options if item["roadmap_action_number"] in missing],
            "required_specific_action_numbers": missing,
            "original_response_sha256": original["response_sha256"],
            "selected_roadmap_action_number": review.decision.roadmap_action_number,
            "secondary_roadmap_action_number": getattr(review.decision, "second_roadmap_action_number", None),
        }
        receipt = {}
        reply = agent.structured_call(input_items=[{"role": "user", "content": [{"type": "input_text", "text":
            "Complete only the requested Roadmap component assessments. The source and full criteria for these "
            "options are supplied. Assess every component independently. Record any contradiction honestly. "
            "The existing decision and other option tests remain in the saved review.\n"
            + json.dumps(requested, ensure_ascii=False)}]}],
            output_model=assessment_repair_model(candidate.candidate_id, missing), receipt=receipt,
            audit_context={"pipeline_stage": "agent_4_target_matching" if target else "agent_3_action_matching",
                "operating_mode": "V28_MISSING_COMPONENT_ASSESSMENT", "source_id": source_id,
                "page_ids": candidate.source_unit_ids, "candidate_ids": [candidate.candidate_id],
                "state_before": requested})
        completed = complete_assessments(review, reply, options)
        checkpoint.save(candidate, options, target, source_id, completed, receipt,
                        source_table=payload.get('source_table_commitment') or payload.get('source_clause_context'),
                        original=original["call_file"])
        agent.audit_logger.log_event(pipeline_stage="roadmap_retrieval", event_type="MATCH_ASSESSMENT_RECOVERED",
            status="PASSED", source_id=source_id, candidate_ids=[candidate.candidate_id],
            page_ids=candidate.source_unit_ids, summary="Completed only the missing selected Action assessment.",
            payload={"assessed_actions": missing, "original_review": original, "repair_receipt": receipt})
        return completed

    def match_batch(self, *, source_id, batch, terminology_support):
        decisions=[]
        for candidate in batch:
            fields=('target_description','target','evidence_quote','extraction_explanation') if target else (
                'policy_action','evidence_quote','extraction_explanation')
            text=' '.join(str(getattr(candidate,k,'')) for k in fields)
            workflow_input = getattr(self, 'workflow_roadmap_inputs', {}).get(candidate.candidate_id, {})
            options = workflow_input.get('roadmap_options') or plan.options(
                candidate_text=text, candidate_domain=candidate.domain.value)
            source_table = workflow_input.get('source_table_commitment') or workflow_input.get('source_clause_context')
            saved=checkpoint.find(candidate,options,target,source_id,source_table=source_table) if checkpoint else None
            if saved is not None:
                decisions.append(saved.decision)
                continue
            required=[r['roadmap_action_number'] for r in options if not r.get('domain_other_action')]
            others=[r['roadmap_action_number'] for r in options if r.get('domain_other_action')]
            payload={'candidate':candidate.model_dump(mode='json'),
                'required_specific_action_numbers':required,'domain_other_action_number':others[-1],
                'domain_other_action_numbers':others,
                'routing_version': ('mechanism-comparison-4' if plan.cross_domain_routing else
                                    'operative-mechanisms-3' if plan.mechanism_routing else 'cross-domain-others-1'),
                'roadmap_options':options,'terminology_support':terminology_support.get(candidate.candidate_id),
                **{key: value for key, value in workflow_input.items() if key != 'roadmap_options'}}
            clause_instructions = (
                'Assess the proposed Roadmap fit using the verified governing clause. '
                'Apply only definitions used by that clause. Operative status is applied separately. '
                if (workflow_input.get('source_clause_context') or {}).get('kind') == 'legislative_clause' else '')
            prior = checkpoint.incomplete(candidate, options, target, source_id,
                source_table=source_table) if checkpoint else None
            connection_failure = ""
            if prior:
                try:
                    review = repair(candidate, options, source_id, payload, prior)
                except MatchingTransportFailure as exc:
                    connection_failure = str(exc)
                except (ValidationError, ValueError, RuntimeError) as exc:
                    if isinstance(exc, RuntimeError) and not isinstance(exc.__cause__, (ValidationError, ValueError)):
                        raise
                    self.audit_logger.log_event(pipeline_stage="roadmap_retrieval",
                        event_type="MATCH_ASSESSMENT_RECOVERY_INCOMPLETE", status="RETRYING",
                        source_id=source_id, candidate_ids=[candidate.candidate_id], summary=str(exc))
                else:
                    decisions.append(review.decision)
                    continue
            general_v1 = bool(profile and profile.get('general_workflow_version'))
            static_task = (
                'Every required_specific_action_numbers entry has its own REQUIRED keyed field in '
                'specific_tests. Return a source-grounded survives flag and reason for every key, '
                'including a brief exclusion for an irrelevant supplied alternative. Every supported option '
                'must include its complete component_assessment inside its own keyed entry. Never place '
                'a domain Other in specific_tests. If any specific Action survives, select the '
                'strongest and set other_tests=null. If none survives, explicitly assess EVERY '
                'domain_other_action_numbers entry in its REQUIRED keyed other_tests field. '
                'Complete each Other component_assessment, including rejected alternatives. '
                'Select the strongest source-supported surviving Other; do not prefer the initial '
                'candidate domain merely because it names the document sector. If no Other survives, exclude. '
                'Candidate validity is separate from the specificity of a Roadmap link. Unresolved '
                'numeric/source evidence cannot be hidden as Low. Use the complete same-source '
                'page images and controlling activity/KPI context. ' + clause_instructions +
                'Select primary and secondary links '
                'only from the supported options. '
                + ('Leave second_Roadmap_Action_linkage null unless a second '
                   'Action has nearly the same degree of relevance and direct source support as the primary match. '
                   if general_v1 else '') +
                'Python assembles the canonical comparison. '
                'Do not return a candidate list or introduce any other Action number.'
            )
            from policy_mapping_v2.workflow import prompt_cache
            cache_layout = prompt_cache.enabled(profile)
            if cache_layout:
                # prompt-cache-v1: same criteria and candidate data, packaged so that the
                # request start is shared by every candidate of the same Roadmap domain.
                shared_messages = prompt_cache.matching_messages(options, candidate.domain.value)
                candidate_payload = {
                    'candidate': candidate.model_dump(mode='json'),
                    'required_specific_action_numbers': required,
                    'domain_other_action_number': others[-1],
                    'domain_other_action_numbers': others,
                    'roadmap_option_numbers': [row['roadmap_action_number'] for row in options],
                    'routing_version': payload['routing_version'],
                    'terminology_support': payload['terminology_support'],
                    **{key: value for key, value in workflow_input.items() if key != 'roadmap_options'},
                }
                candidate_text = (
                    f'Source isolation key: {source_id}. Review ONLY candidate {candidate.candidate_id}. '
                    + clause_instructions + '\n'
                    + json.dumps(candidate_payload, ensure_ascii=False, separators=(',', ':'))
                )
                schema = single_review_model(candidate.candidate_id, options, target, revision=GENERIC_REVISION)
            elif general_v1:
                shared_criteria = {
                    row['roadmap_action_number']: row
                    for row in sorted(options, key=lambda item: item['roadmap_action_number'])
                }
                shared_message = {
                    'role': 'user',
                    'content': [{'type': 'input_text', 'text': (
                        static_task + '\nShared complete Roadmap criteria:\n'
                        + json.dumps(shared_criteria, ensure_ascii=False, separators=(',', ':'))
                    )}],
                }
                candidate_payload = {
                    'candidate': candidate.model_dump(mode='json'),
                    'required_specific_action_numbers': required,
                    'domain_other_action_number': others[-1],
                    'domain_other_action_numbers': others,
                    'roadmap_option_numbers': [row['roadmap_action_number'] for row in options],
                    'routing_version': payload['routing_version'],
                    'terminology_support': payload['terminology_support'],
                    **{key: value for key, value in workflow_input.items() if key != 'roadmap_options'},
                }
                candidate_text = (
                    f'Source isolation key: {source_id}. Review ONLY candidate {candidate.candidate_id}.\n'
                    + json.dumps(candidate_payload, ensure_ascii=False, separators=(',', ':'))
                )
                schema = single_review_model(candidate.candidate_id, options, target, revision=7)
            else:
                task = (f'Source isolation key: {source_id}. Review ONLY candidate {candidate.candidate_id}. '
                        + static_task + '\n' + json.dumps(payload, ensure_ascii=False))
                schema = single_review_model(candidate.candidate_id, options, target, revision=6)
            failure=connection_failure
            output = None
            draft = None
            accepted = False
            for attempt in range(0 if connection_failure else 2):
                receipt={}
                try:
                    if cache_layout:
                        request_items = [*shared_messages, {'role': 'user', 'content': [{'type': 'input_text',
                            'text': candidate_text + ('\nCorrect this candidate only: ' + failure if failure else '')}]}]
                    elif general_v1:
                        request_items = [shared_message, {'role': 'user', 'content': [{'type': 'input_text',
                            'text': candidate_text + ('\nCorrect this candidate only: ' + failure if failure else '')}]}]
                    else:
                        request_items = [{'role':'user','content':[{'type':'input_text',
                            'text':task+('\nCorrect this candidate only: '+failure if failure else '')}]}]
                    output=self.structured_call(input_items=request_items,
                        output_model=schema,receipt=receipt,audit_context={
                            'pipeline_stage':'agent_4_target_matching' if target else 'agent_3_action_matching',
                            'operating_mode':'V28_SINGLE_CANDIDATE_SPECIFIC_THEN_OTHER','source_id':source_id,
                            'page_ids':candidate.source_unit_ids,'candidate_ids':[candidate.candidate_id],
                            'state_before':payload})
                except MatchingTransportFailure as exc:
                    failure = str(exc)
                    break
                except (ValidationError, json.JSONDecodeError, IncompleteProviderResponse, RuntimeError) as exc:
                    if not isinstance(exc if not isinstance(exc, RuntimeError) else exc.__cause__,
                                      (ValidationError, json.JSONDecodeError, IncompleteProviderResponse)):
                        raise
                    failure = 'The candidate response did not satisfy its structured schema.'
                    break
                try:
                    review=as_review(output,target)
                    draft = review.decision
                    check_review(review, options, allow_other_secondary=general_v1,
                                 expected_candidate_id=candidate.candidate_id)
                except ValueError as exc:
                    failure=str(exc)
                    self.audit_logger.log_event(pipeline_stage='roadmap_retrieval',
                        event_type='DOMAIN_REVIEW_INCOMPLETE',status='FAILED',source_id=source_id,
                        candidate_ids=[candidate.candidate_id],summary=failure,payload={'attempt':attempt+1})
                    continue
                if checkpoint:
                    checkpoint.save(candidate,options,target,source_id,review,receipt,source_table=source_table)
                self.audit_logger.log_event(pipeline_stage='roadmap_retrieval',
                    event_type='DOMAIN_SPECIFIC_OTHER_REVIEW',status='PASSED',source_id=source_id,
                    candidate_ids=[candidate.candidate_id],
                    summary='One source-bound candidate completed every required specific test and Other routing.',
                    payload={'matcher_version':('single-v8' if cache_layout else 'single-v7' if general_v1 else 'single-v6'),'criteria_version':'2.8',
                             'review':review.model_dump(mode='json'),'receipt':receipt})
                decisions.append(review.decision)
                accepted = True
                break
            if not accepted:
                from policy_mapping_v2.core.orchestrator import _human_review_match_decision
                cls = UnresolvedTargetMatch if target else UnresolvedActionMatch
                if draft is None:
                    draft = cls.model_construct(candidate_id=candidate.candidate_id,
                        outcome=MatchOutcome.EXCLUDE, evaluated_options=[], explanation=failure)
                reason = 'The candidate review remained incomplete. ' + failure
                held = _human_review_match_decision(draft, options, reason=reason)
                decisions.append(cls.model_validate(held.model_dump(mode='json')))
                self.audit_logger.log_event(pipeline_stage='roadmap_retrieval',
                    event_type='DOMAIN_REVIEW_UNRESOLVED',status='PARTIAL',source_id=source_id,
                    candidate_ids=[candidate.candidate_id],page_ids=candidate.source_unit_ids,summary=reason)
        return decisions
    agent._match_batch=MethodType(match_batch,agent)
    return agent


def bind_profile_methods(pipeline, rows):
    """Bind criteria-dependent production methods to an isolated namespace."""
    from policy_mapping_v2.core.orchestrator import FiveAgentPolicyMappingPipeline
    from policy_mapping_v2.core import deterministic_validator
    profile = getattr(getattr(pipeline, 'agent_factory', None), 'profile', None)
    plan = DomainCriteria(rows, mechanism_routing=getattr(pipeline, '_mechanism_review', True),
                          cross_domain_routing=uses_cross_domain_routing(profile))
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
