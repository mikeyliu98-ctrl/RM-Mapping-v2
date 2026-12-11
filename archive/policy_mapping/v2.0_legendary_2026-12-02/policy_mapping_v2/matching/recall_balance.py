"""Recall-balance supplement, version 5 (Kenya Vision 2030 review, 2026-11-26; v4: five-run review, 2026-11-24/25).

Version 5 (first non-legislative test, docs/validation/kenya-vision-2030-review-2026-11-26):
A. Agrifood-nexus scope gate (``scope_gate``). Inclusive Policies Actions 9A, 9M, 9N, 9O and Data
   Other 0L stay included only when the measure itself names an agrifood, natural-resource or rural
   object or actor (9A also accepts a named vulnerable group, per its own disqualifier; 9O also
   accepts a social-protection mechanism or an equity- or vulnerable-group-targeted fund or credit). A section
   heading never supplies the link. Applied in Python to every final decision, whichever path
   produced it (first validation, inclusion challenge or majority vote).
B. Routing for general agriculture and producer markets (3L, 3N) and land-use policies (6O, 0H, 6M).
C. Cross-document Other readings: 6O admits land-use policies and plans; 3N admits measures on
   agricultural products generally.
D. Extraction supplements: prose lists, numbers inside action sentences, one mechanism per row,
   and a document-level implementation status.


Only the profile ``contextual_v2_8_recall_balance`` loads this supplement. Each
behaviour is switched on by the frozen profile's ``recall_balance_version``, so
runs frozen under earlier profiles replay exactly as before.

What it changes, by fix number in the review:

1. Inclusion challenge. When Agent 3 and Agent 5 agree to exclude a
   source-verified candidate for a substantive Roadmap reason (outcome,
   mechanism, object, qualifier, scale, a better Action, or instrument), and
   Agent 3 had matched the intervention and object of some option, one more
   independent Agent 5 review looks for the strongest supported linkage. If it
   finds one, a blind third ballot chooses between the exclusion and the
   proposed inclusion. Two independent ballots out of three decide.
2. Instrument never excludes. An exclusion whose only objection is the
   instrument label keeps Agent 3's linkage. The existing instrument checks then
   export the label as ``Unverified`` unless a source-bound correction is
   verified. Instrument-only focused reviews no longer count against the cap,
   and an instrument problem in a review's answer never fails the review.
3. Governing mandate. ``RULES`` explains how a verified institution mandate may
   supply the outcome; ``evidence/legislative_context.py`` binds it.
6. A mechanism crosswalk for all ten Roadmap domains (``PRINCIPLES``) with
   per-Action readings (``CALIBRATION``), and routing cues (``recall_routes``)
   that offer each mechanism's sector home for comparison. Version 3 replaced
   the Livestock-only calibration of version 2. Version 4 narrowed two
   readings that misfired in the 09:27 run (coordination mechanisms and
   service-delivering institutions) and added the faithful-wording principle.

Version 4 also adds ``evidence/measure_wording.py`` (faithful wording, one-subject
regulation lists, derived clause citations), late-seat joining in Stage 7,
memorandum-versus-operative reconciliation and an OCR-tolerant quote check.
7. ``near_duplicate`` drops Stage 7 drafts that restate an existing candidate's
   clause before they are matched again.

Fixes 4 and 5 (splitting lettered bundles, lettered-item coverage) live with the
other legislative source repairs in ``evidence/``.
"""
from copy import deepcopy
import json
import re

from policy_mapping_v2.core.document_processing.payloads import build_candidate_context
from policy_mapping_v2.core.schemas import CandidateType, ErrorCode, MatchOutcome, ReviewDecision

VERSION = 'recall-balance-v5'

# Substantive Roadmap-fit reasons that a second independent look can overturn.
# Source failures, non-policy text, composites and disqualifiers are never challenged.
CHALLENGE_CODES = frozenset({
    ErrorCode.WRONG_OUTCOME, ErrorCode.WRONG_MECHANISM, ErrorCode.WRONG_OBJECT,
    ErrorCode.WRONG_INSTRUMENT, ErrorCode.MISSING_QUALIFIER, ErrorCode.BETTER_ACTION_EXISTS,
    ErrorCode.WRONG_SCALE,
})

# Corporate, financial and staffing machinery. These never get a challenge or a mandate.
ADMINISTRATIVE = re.compile(
    r'\b(?:sue|sued|suing|body corporate|common seal|perpetual succession|contracts?|'
    r'(?:movable|immovable) property|borrow\w*|loans?|overdraft|annual (?:budget|estimates)|'
    r'accounts?|audit\w*|financial year|remuneration|salar(?:y|ies)|allowances?|pensions?|'
    r'recruit\w*|senior management|staff\w*|organi[sz]ational structure|corporate image|'
    r'headquarters|quorum|meetings? of the board|chairperson|vice-chairperson|vacanc\w*|'
    r'term of office|gifts?|donations?|investment of (?:surplus )?funds|seal of the|bank accounts?|'
    r'capital and recurrent expenditure|reserves of the|assets of the)\b', re.I)

RULES = '''Recall-balance supplement (recall-balance-v5). It takes precedence over older exclusion guidance.
Instrument: the policy-instrument label never decides Roadmap fit. When a measure passes the Roadmap
criteria and only its instrument label is unsupported, keep the linkage, report WRONG_INSTRUMENT, and
make G6 the only failed gate. Python records the label as Unverified unless a source-bound correction
is verified. Never exclude a measure only because its instrument is wrong.
Governing mandate: when governing_mandate is supplied, it is the verified identity and lead function of
the institution that the source makes responsible for this measure. A substantive sector function of
that institution (regulation, standards, licensing, inspection, service delivery, research,
conservation, data, training or coordination) serves that mandate. The outcome stated in the mandate
can therefore satisfy the Roadmap outcome requirement for this measure. The mandate cannot supply an
intervention, object or mechanism that the measure itself lacks. Corporate status, property,
contracts, borrowing, budgets, accounts, staffing, meetings and generic "perform such other functions"
clauses never inherit a mandate.
Agrifood nexus: Inclusive Policies 9A, 9M, 9N, 9O and Data Other 0L apply only when the measure itself
names an agrifood, food, natural-resource, land, water, forest or rural object or actor (9A may instead
name a vulnerable group whose rights or access to justice it protects; 9O may instead be a social-protection
mechanism, or a fund or credit mechanism aimed at equity or a named vulnerable group). A section heading such as
"Gender, Youth and Vulnerable Groups" or "Inclusive Trade" never supplies that link. General governance
(anti-corruption, public-service, electoral, parliamentary, housing, general business or general
education and health measures) is outside the Roadmap: exclude it with MISSING_QUALIFIER. Python
enforces this on every final decision.'''.strip()

CHALLENGE_TASK = '''Inclusion-challenge review. Earlier reviews excluded this source-verified candidate; their
reasons are withheld so that this review is independent. Find the strongest Roadmap linkage the
complete source supports. Test every supplied option against its full criteria, specific Actions
before a domain Other, and use source_clause_context and any governing_mandate as the rules allow.
Include the measure when one option passes every applicable criterion. Otherwise confirm the exclusion
with the substantive failure codes. Generic sector relevance, an institution's name or a sibling
function's outcome is not enough. Never request human review.'''.strip()

TIE_BREAK_TASK = ('An exclusion (REVIEW) and a proposed inclusion (MATCH) were reached independently for '
                  'this source-verified candidate. Choose the position the complete source and the full '
                  'Roadmap criteria support. Return only MATCH or REVIEW and a brief reason. The IDs are '
                  'alternatives, not a preferred order. Do not invent a third linkage.')

# Version 3: each reading is stated once per mechanism family and applied in all ten
# Roadmap domains. Version 2 calibrated codes from the Livestock Bill alone, which
# would have sent forest-board seats to 9O instead of 5F and national-county water
# coordination to 9O instead of 6M. The Roadmap has sector homes for several
# mechanisms; a cross-cutting or Other code applies only where no sector home fits.
PRINCIPLES = (
    ('Inherent outcome',
     'When the measure is itself one of an Action\'s listed qualifying interventions, or, for a domain Other, '
     'a substantive sector intervention, the outcome that intervention serves is its evident purpose. Do not '
     'exclude it only because the clause does not restate that outcome. A substantive sector intervention '
     'regulates, licenses, registers, inspects or sets standards for the domain\'s value chain (its inputs, '
     'products, equipment, infrastructure, processors and traders), or delivers services, infrastructure, '
     'training, research or market development to it. The measure must still be operative and specific. '
     'Reviewed rules for quantitative indicators, such as the Fisheries Other rule for counts, still apply.'),
    ('Delivery versus governance',
     'Choose the Action whose own qualifying interventions name the measure\'s mechanism. Planning, '
     'coordination, enforcement, policy advice, research coordination, partnerships and resource '
     'mobilisation by an agency are governance mechanisms. Map them to the sector\'s governance Action '
     'where the Roadmap has one (2C fisheries and aquaculture governance; 6M land and water policy '
     'coordination; 6K collaborative land and water governance; 5F participatory forest and wetland '
     'governance; 9N science-policy interface). Otherwise map them to the domain Other, never to an '
     'Action that requires direct delivery (such as 1C veterinary services, 3F integrated pest management, '
     '3K extension, 5A protection instruments) unless the measure itself delivers that service.'),
    ('Participation and representation',
     'Stakeholder seats on a board, council or committee, nomination and appointment safeguards for gender, '
     'region, ethnicity and disability, consultation and shared decision-making belong to the sector\'s '
     'participation Action where one exists: 5F for forests and wetlands, 6K for land and water, 2E or 2C for '
     'fisheries and aquaculture. Otherwise they belong to 9O. One body\'s list of stakeholder seats is one '
     'measure, even when different bodies nominate or appoint them. Ex officio seats for officials are not '
     'participation.'),
    ('Coordination across governments',
     'A standing mechanism whose purpose is coordination between levels of government or between agencies '
     '(an intergovernmental forum, a joint committee, a consultation framework, harmonised policy-making '
     'across governments) belongs to 6M for land or water policy, to 2C for fisheries and aquaculture, and '
     'otherwise to 9O. A sector body that plans, coordinates or implements its own sector programme in '
     'consultation or collaboration with subnational governments or other agencies is not such a mechanism: '
     'map it by the programme\'s own mechanism under the delivery-versus-governance principle (for example '
     'the sector governance Action or the domain Other).'),
    ('Records and information',
     'Registers, databases, identification and traceability, statistics, market intelligence and information '
     'access belong to the sector data Action where one exists: 2F fisheries data and management plans, 5D '
     'forest and wetland monitoring, 0H land-tenure, aquatic-resource and forest-use registries, 0F '
     'sex-disaggregated data. Otherwise they belong to 0L.'),
    ('Finance',
     'Credit, guarantees, insurance, funds and incentives belong to the sector finance Action where one exists: '
     '2H fisheries, 5E forests and wetlands, 7D food-loss investment, 3M crop risk-management and support '
     'reform. Otherwise they belong to 9J when they build risk management or financial inclusion, and '
     'to the domain Other when they do not.'),
    ('Rights',
     'Producer-data rights belong to 0K. Resource access and tenure belong to 2E, 5H or 6L by sector. '
     'Intellectual-property rights of breeders and other producers, and their recognition as custodians of '
     'genetic resources, belong to 9O.'),
    ('Food safety',
     'Food-safety services, standards and consumer protection for food of animal, aquatic or plant origin '
     'belong to 4K when no specific diet Action fits.'),
    ('Not a measure',
     'These are context, not separate measures: the objects, purposes or guiding principles of an Act; '
     'establishing, naming or designating an administrative, regulatory or advisory body (an authority, board, '
     'council, commission or committee) by itself; procedural details of a regulation-making power (records, '
     'storage, declarations, warranties, sampling procedures, forms); corporate, staffing and financial powers '
     'of an agency; and an explanatory-memorandum summary of any of these. Establishing or operating an '
     'institution or facility that itself delivers sector services is a measure: training institutes and '
     'colleges, laboratories, research stations, gene banks, breeding or seed centres, nurseries, markets, '
     'abattoirs, landing sites, extension or service centres, and similar infrastructure.'),
    ('Agrifood nexus',
     'Inclusive Policies and Data Other are not homes for measures outside agrifood systems. The measure, '
     'not its section heading, must name the agrifood, natural-resource or rural object or actor. Producer '
     'groups, farm-product markets and agricultural processing belong to Crops (3L market access and value '
     'addition; 3N otherwise), with Livestock or Fisheries Other when those products are named.'),
    ('Faithful wording',
     'The measure is what the source commits to, with its force and role. "May", "has the power to" or '
     '"may be subject to" is a power or a possibility, not a duty; "support", "facilitate", "promote" or '
     '"encourage" something is a supporting role, not doing it. Judge the measure the source states. A '
     'description that overstates force or role is corrected before matching; it is not by itself a reason '
     'to exclude a measure that the quote supports.'),
)

_SECTOR_OTHER = ('Sector-regulator reading: a statutory function that regulates, licenses, registers, inspects or '
                 'sets standards for this domain\'s value chain, or delivers services, infrastructure, training, '
                 'research or market development to it, qualifies here when no specific Action passes, without '
                 'restating its outcome. The objects of an Act, establishing a body by itself, procedural '
                 'details of a regulation-making power, and corporate, staffing or financial powers do not.')

# Per-code readings frozen into each affected Action's criteria (where each mechanism belongs).
CALIBRATION = {
    '1A': ('Genetic-improvement services and their regulation are 1A interventions: performance recording, '
           'genetic evaluation, breeding-value estimation, pedigree certification, germplasm production and '
           'distribution, reproductive technologies, breeding programmes and breeding centres. Animal '
           'identification and traceability stay with Data.'),
    '1C': ('Direct animal-health delivery only: vaccination, vaccine production and reserves, surveillance and '
           'diagnosis, quarantine and disease-related movement control, treatment, and disease-control advice or '
           'technical services to farmers. Planning, coordination, standards enforcement, policy advice, research '
           'coordination and resource mobilisation by a disease-eradication agency stay under 1J; rehabilitating '
           'land freed from tsetse through land-use planning is Soil and Water.'),
    '1J': _SECTOR_OTHER + ' Examples: hive products, leather-goods manufacturing, livestock structures.',
    '2C': ('Fisheries and aquaculture governance home: national or regional coordination mechanisms, regulatory '
           'and licensing frameworks, and management institutions for the sector.'),
    '2E': 'Equitable access, tenure and inclusive licensing for small-scale fishers and fish farmers.',
    '2F': 'Fisheries data systems, stock or fleet monitoring, fisheries assessments and management plans.',
    '2H': 'Credit, guarantees and investment vehicles dedicated to sustainable fisheries.',
    '3F': ('Requires an integrated pest management package; plant-health coordination or enforcement without '
           'IPM stays under Crops Other.'),
    '3M': 'Crop risk-management instruments and reform of farm support for sustainable practices.',
    '3N': (_SECTOR_OTHER + ' Measures on agriculture or agricultural products generally (agricultural policy '
           'legislation, agro-processing, value addition to local agricultural products, sugar or other crop '
           'value chains) qualify here when 3L does not pass; "not crop-specific" is not a reason to exclude a '
           'general agricultural measure (recall-balance-v5).'),
    '4K': ('Food-safety services, standards and consumer protection for food of animal, aquatic or plant '
           'origin when no specific diet Action fits.'),
    '5A': ('Requires a protection instrument (ban, moratorium, protected area, anti-encroachment enforcement, '
           'conservation incentive); planning or coordination alone is not 5A.'),
    '5D': 'Forest and wetland monitoring of carbon, degradation, restoration or biodiversity.',
    '5E': 'Public, private or blended finance dedicated to forest or wetland protection and restoration.',
    '5F': ('Stakeholder, community, Indigenous and women\'s seats and engagement in forest or wetland governance; '
           'one body\'s seat list is one measure.'),
    '5N': _SECTOR_OTHER,
    '6K': ('Stakeholder seats and collaborative decision-making in land or water governance; one body\'s seat '
           'list is one measure.'),
    '6M': ('Coordination of land or water policy across sectors or levels of government, including '
           'national-subnational mechanisms with defined authority.'),
    '6O': (_SECTOR_OTHER + ' Strategies, plans, regulations or programmes for conserving, rehabilitating or '
           'sustainably managing rangelands or grazing land also qualify. Land is a Soil and Water object: '
           'national or agricultural land-use policies, land-use master plans, irrigation expansion without an '
           'efficiency condition, and water conveyance or harvesting works qualify here when no specific Action '
           'passes (recall-balance-v5).'),
    '7D': 'Coordinated public and private investment to reduce food loss and waste.',
    '7J': _SECTOR_OTHER,
    '8R': _SECTOR_OTHER,
    '9J': ('Risk-sharing, agricultural lending, insurance and financial inclusion mechanisms not dedicated to '
           'one sector\'s own finance Action.'),
    '9N': ('Advice to government on policy and research priorities, and structured science-policy dialogue, '
           'about agrifood, natural-resource or climate policy. A general parliamentary or public-policy '
           'research service is outside the Roadmap (recall-balance-v5).'),
    '9A': ('Rule of law and access to justice only where the measure concerns agrifood systems, natural '
           'resources, land or climate, or names a vulnerable group whose rights or justice it protects. '
           'General anti-corruption, judicial-capacity, compliance-culture, electoral or security reforms are '
           'outside the Roadmap (its own disqualifier) (recall-balance-v5).'),
    '9M': ('Knowledge exchange on inclusive agrifood, nutrition, climate or social-protection policy only '
           '(recall-balance-v5).'),
    '9O': ('Participation home for sectors without their own participation Action (for example livestock, crops '
           'and food systems): stakeholder seats on a board or council, appointment and nomination safeguards '
           'for gender, region, ethnicity and disability, standing national-subnational coordination mechanisms '
           'outside land, water and fisheries, and breeders\' intellectual-property rights. A sector programme '
           'planned in consultation with counties is not a coordination mechanism. One body\'s seat list is '
           'one measure; '
           'ex officio seats of officials are not participation. The measure must name an agrifood, '
           'natural-resource or rural object or actor, or be a social-protection mechanism or a fund or credit '
           'mechanism aimed at equity or a named vulnerable group; a vulnerable-group heading, general housing, '
           'informal-sector, youth-centre or special-needs programme is outside the Roadmap (recall-balance-v5).'),
    '0H': 'Land-tenure, aquatic-resource-use and forest-use registries and monitoring.',
    '0L': ('Registers, databases, identification and traceability, statistics, market intelligence and '
           'information access when no specific data Action fits.'),
}


def enabled(pipeline):
    profile = getattr(getattr(pipeline, 'agent_factory', None), 'profile', None)
    return bool(profile and profile.get('recall_balance_version') == VERSION)


def calibrated(rows):
    """True for a frozen Roadmap snapshot that carries this supplement (used by routing)."""
    return any(VERSION in str(row.get('workflow_calibration', '')) for row in rows)


def apply_profile(profile):
    """Freeze the supplement into a loaded profile (called by rules/profiles.py)."""
    catalogue = {row['roadmap_action_number']: row for row in profile['roadmap']}
    for number, text in CALIBRATION.items():
        row = catalogue[number]
        row['minimum_match_rule'] += f' Workflow-reviewed interpretation ({VERSION}): ' + text
        row['workflow_calibration'] = '+'.join(filter(None, (row.get('workflow_calibration'), VERSION)))
    protocol = ('Recall-balance mechanism crosswalk, applied in every Roadmap domain. Apply it before older '
                'examples for the same pathway; it does not waive unrelated qualifiers or disqualifiers.\n'
                + '\n'.join(f'{name}: {text}' for name, text in PRINCIPLES))
    for name in ('action_matching', 'target_matching', 'mapping_validation', 'omission_audit', 'zero_row_challenge'):
        profile['instructions'][name] += '\n\n' + RULES + '\n\n' + protocol
    profile['matching_protocol'] += '\n\n' + protocol
    faithful = dict(PRINCIPLES)['Faithful wording']
    profile['instructions']['action_extraction'] += (f'\n\nRecall-balance wording rule ({VERSION}): ' + faithful
        + ' Write each action with the force and role the source states (for example "Permit", "Empower", '
          '"Support"), keeping every condition.')
    profile['instructions']['action_extraction'] += '\n\n' + EXTRACTION_SUPPLEMENT
    profile['instructions']['target_extraction'] += '\n\n' + TARGET_SUPPLEMENT
    for name in ('action_matching', 'target_matching', 'mapping_validation'):
        profile['instructions'][name] += ('\n\nStatus notice (recall-balance-v5): decide it from the document '
            'as a whole. An adopted national vision, plan or strategy with scheduled projects uses '
            '"Approved measure. Implementation is planned or pending."')
    profile['recall_balance_version'] = VERSION
    profile['inclusion_challenge_instructions'] = CHALLENGE_TASK


# Routing (version 3). Matching only compares the Actions it is shown, so a measure
# whose sector home lies in another domain must be offered that home. These cues add
# comparisons; they never decide a match.
SECTOR_TERMS = {
    'Livestock': ('livestock', 'veterin', 'animal', 'breed', 'germplasm', 'ruminant', 'poultry', 'cattle',
                  'pastoral', 'leather', 'hides', 'skins', 'meat', 'milk', 'dairy', 'eggs', 'honey', 'apicultur',
                  'beekeep', 'hive', 'abattoir', 'slaughter', 'tsetse', 'trypanosom', 'goats', 'sheep', 'pigs',
                  'camel', 'beef', 'wool', 'feedstuff', 'fodder'),
    'Fisheries and Aquaculture': ('fish', 'aquacultur', 'maricultur', 'aquatic', 'seaweed', 'mollus',
                                  'shellfish', 'trawl', 'landing site'),
    'Crops': ('crop', 'horticultur', 'seed', 'agronom', 'fertili', 'pesticid', 'cultivar', 'tillage', 'cereal',
              'maize', 'rice', 'wheat', 'fruit', 'vegetable', 'orchard', 'agrochemical', 'plant health',
              'plant protection', 'agricultur', 'farm', 'smallholder', 'small holder', 'agro', 'cash crop',
              'producer business', 'primary producer', 'sugar', 'coffee'),
    'Forests and Wetlands': ('forest', 'wetland', 'mangrove', 'peat', 'afforest', 'deforest', 'timber', 'wood',
                             'charcoal', 'trees', 'agroforest', 'logging', 'woodland'),
    'Soil and Water': ('soil', 'water', 'irrigat', 'watershed', 'basin', 'drainage', 'erosion', 'land use',
                       'land-use', 'land tenure', 'groundwater', 'catchment', 'borehole', 'rangeland', 'pasture'),
    'Food Loss and Waste': ('food loss', 'food waste', 'post-harvest', 'postharvest', 'spoilage', 'cold chain',
                            'cold storage', 'shelf life'),
    'Clean Energy': ('renewab', 'solar', 'biogas', 'bioenerg', 'biofuel', 'electrif', 'energy'),
    'Enabling Healthy Diets for All': ('diet', 'nutriti', 'fortifi', 'school meal', 'school feeding',
                                       'food safety', 'consumer protection'),
}
_SECTOR_HOME = {  # where a sector's regulation and services go when no specific Action passes
    'Livestock': '1J', 'Fisheries and Aquaculture': '2C', 'Crops': '3N', 'Forests and Wetlands': '5N',
    'Soil and Water': '6O', 'Food Loss and Waste': '7J', 'Clean Energy': '8R',
    'Enabling Healthy Diets for All': '4K',
}
_PATTERNS = {name: re.compile(pattern) for name, pattern in {
    'seats': r'\b(?:seats?|nominat\w*|appoint\w*|represent\w*|membership)\b',
    'body': r'\b(?:board|council|committee|commission|forum|assembly|authority)\b',
    'safeguard': r'\b(?:gender|regional balance|disabilit\w*|ethnic\w*)\b',
    'consult': (r'\b(?:public participation|public consultation|stakeholder consultation|stakeholder engagement|'
                r'co-management|participatory|consultation with (?:the )?(?:public|stakeholders|communit\w*))\b'),
    'coordinate': r'\b(?:co-?ordinat\w*|intergovernmental|inter-agency|harmoni[sz]\w*)\b',
    'mechanism': r'\b(?:mechanisms?|forums?|fora|frameworks?|platforms?|intergovernmental|inter-agency|joint)\b',
    'levels': r'\b(?:national|county|counties|state|provinc\w*|local government|municipal\w*|agencies|ministr\w*)\b',
    'data': (r'\b(?:databases?|registers?|statistic\w*|census|surveys?|traceab\w*|identification|'
             r'information systems?|market intelligence|monitoring)\b'),
    'tenure': r'\b(?:tenure|land use|resource use|forest use)\b',
    'finance': r'\b(?:credit|loans?|guarantee\w*|insurance|funds?|financ\w*|grants?|incentives?|subsid\w*)\b',
    'food_safety': r'\b(?:food safety|safety of foods?|consumer protection|foods? of (?:animal|plant) origin)\b',
    'regulate': r'\b(?:regulat\w*|licen[cs]\w*|registration|inspect\w*|standards?|certif\w*|capacity building|training)\b',
    # v5 routing cues
    'market': (r'\b(?:markets?|marketing|wholesale|retail|value[- ]add\w*|adding value|branding|processing|'
               r'agro-?processing|supply chains?|co-?operatives?|producer business groups?)\b'),
    'producer': (r'\b(?:farmers?|smallholders?|small holders?|primary producers?|producers?|pastoralists?|'
                 r'producer business groups?|co-?operative movement)\b'),
    'general_agriculture': r'\b(?:agricultur\w*|farm products?|agro-?\w*)\b',
    'land_plan': r'\b(?:land[- ]use (?:polic\w*|plans?|master plans?|planning)|land use master plan)\b',
}.items()}


def _normalise(text):
    return ' '.join(str(text).casefold().split())


def sectors(text):
    text = _normalise(text)
    return [domain for domain, terms in SECTOR_TERMS.items()
            if any(re.search(r'\b' + re.escape(term), text) for term in terms)]


def sector_cue(domain, text):
    text = _normalise(text)
    return sum(bool(re.search(r'\b' + re.escape(term), text)) for term in SECTOR_TERMS.get(domain, ()))


def recall_routes(text):
    """Roadmap codes a measure must be compared with, by mechanism family and sector."""
    text = _normalise(text)
    found = set(sectors(text))
    has = {name: bool(pattern.search(text)) for name, pattern in _PATTERNS.items()}
    fish, forest = 'Fisheries and Aquaculture' in found, 'Forests and Wetlands' in found
    land_water = 'Soil and Water' in found
    codes = []
    if (has['seats'] and has['body']) or (has['safeguard'] and has['seats']) or has['consult']:
        codes += ['9O', *(['5F'] if forest else []), *(['6K'] if land_water else []), *(['2E', '2C'] if fish else [])]
    if has['coordinate'] and has['levels'] and has['mechanism']:
        codes += ['9O', *(['6M'] if land_water else []), *(['2C'] if fish else [])]
    if has['data']:
        codes += ['0L', *(['2F'] if fish else []), *(['5D'] if forest else []), *(['0H'] if has['tenure'] else [])]
    if has['finance']:
        codes += ['9J', *(['2H'] if fish else []), *(['5E'] if forest else []),
                  *(['3M'] if 'Crops' in found else []), *(['7D'] if 'Food Loss and Waste' in found else [])]
    if has['food_safety']:
        codes.append('4K')
    if has['regulate']:
        codes += [_SECTOR_HOME[domain] for domain in found]
    # v5: producer markets and value addition, general agriculture, land-use policy.
    if has['market'] and (has['producer'] or found & {'Crops', 'Livestock', 'Fisheries and Aquaculture'}):
        codes += ['3L', '3N', *(['1J'] if 'Livestock' in found else []),
                  *(['2J'] if 'Fisheries and Aquaculture' in found else [])]
    elif has['producer'] or 'Crops' in found and has['general_agriculture']:
        codes += ['3N', *(['1J'] if 'Livestock' in found else [])]
    if has['land_plan']:
        codes += ['6O', '0H', '6M']
    return tuple(dict.fromkeys(codes))


# v5 scope gate. Text the measure itself must contain (description, quote, coverage), plus the
# Python-verified governing clause of a legislative measure. Plan headings and other surrounding
# context are deliberately not read: the Kenya Vision 2030 run included housing, informal
# trade and anti-corruption because a section heading supplied an "inclusion" outcome.
SCOPE_GATED = frozenset({'9A', '9M', '9N', '9O', '0L'})
_NEXUS_EXTRA = ('agrifood', 'agri-food', 'food', 'farm', 'rural', 'pastoral', 'nomad', 'land', 'natural resource',
                'climate', 'drought', 'arid', 'asal', 'river', 'canal', 'dam', 'hydro', 'meteorolog',
                'weather', 'rainfall', 'flood', 'biodivers', 'wildlife', 'producer', 'village')
_SOCIAL_PROTECTION = ('social protection', 'safety net', 'social safety', 'cash transfer', 'social assistance',
                      'social insurance', 'social registr')
_INCLUSIVE_FINANCE = ('fund', 'credit', 'loan', 'microfinanc', 'micro-financ', 'grant', 'financial inclusion')
_EQUITY = ('equit', 'inequalit', 'devolved', 'local communit', 'marginal')
_VULNERABLE = ('women', 'woman', 'girl', 'gender', 'widow', 'youth', 'disab', 'indigenous', 'poor', 'poverty',
               'low-income', 'low income', 'vulnerable', 'marginali', 'orphan', 'child', 'minorit', 'elderly')


def _has(text, terms):
    return any(re.search(r'\b' + re.escape(term), text) for term in terms)


def nexus_terms():
    generic = {'energy', 'electrif'}  # a general energy-sector reform is not an agrifood link
    return tuple(dict.fromkeys(term for terms in SECTOR_TERMS.values() for term in terms
                               if term not in generic)) + _NEXUS_EXTRA


def _verified_clause_context(item):
    """Python-verified governing clause of a legislative measure (never a plan's section heading).

    A Bill's appointment safeguard or information duty takes its sector from the institution its
    governing clause names ("the Board of the Kenya Livestock Research Organisation"). That clause is
    bound from the native text by evidence/legislative_context.py, so it may supply the link. Prose
    documents carry no such context, so headings still cannot.
    """
    context = item.get('source_clause_context')
    if not isinstance(context, dict) or context.get('kind') != 'legislative_clause':
        return ''
    heading = context.get('institution_heading') or {}
    parts = [context.get('governing_text'), heading.get('text') if isinstance(heading, dict) else heading,
             json.dumps(context.get('governing_mandate') or '', ensure_ascii=False),
             json.dumps(context.get('definitions') or '', ensure_ascii=False)]
    return ' '.join(str(part or '') for part in parts)


def scope_text(item):
    return _normalise(' '.join(str(item.get(key) or '') for key in (
        'policy_action', 'proposed_policy_action', 'target_description', 'proposed_target_description',
        'atomic_measure', 'evidence_quote', 'evidence_span', 'beneficiary_or_coverage')))


def _sector_in_compact(text):
    """Sector terms in OCR-spaced text ("L I VESTOCK"). Long terms only, so "dam" never matches "fundamental"."""
    compact = re.sub(r'[^a-z]', '', text.casefold())
    return any(len(term) >= 6 and re.sub(r'[^a-z]', '', term) in compact for term in nexus_terms())


def governing_scope(item):
    """True when a verified governing clause or a sector-named document title supplies the agrifood link.

    A sector law ("The Livestock Bill, 2024") covers its sector throughout. A plan title such as
    "Vision 2030" names no sector, so it supplies nothing.
    """
    for text in (_verified_clause_context(item), str(item.get('policy_document') or '')):
        if text and (_has(_normalise(text), nexus_terms()) or _sector_in_compact(text)):
            return True
    return False


def scope_failure(code, item):
    """Reason a Roadmap code fails the agrifood-nexus gate for this measure, or None."""
    if code not in SCOPE_GATED:
        return None
    text = scope_text(item)
    if _has(text, nexus_terms()) or governing_scope(item):
        return None
    if code == '9A' and _has(text, _VULNERABLE):
        return None
    # 9O's own outcomes include social protection and equitable finance. A social-protection mechanism,
    # or a fund or credit mechanism aimed at equity or a named vulnerable group (devolved funds against
    # inequality, a youth enterprise fund), is an inclusive-policy instrument in its own right. Housing,
    # facilities, training and general governance are not (user decision, benchmark reference 1.2.1).
    if code == '9O' and (_has(text, _SOCIAL_PROTECTION) or (
            _has(text, _INCLUSIVE_FINANCE) and _has(text, _VULNERABLE + _EQUITY))):
        return None
    return ('The measure names no agrifood, food, natural-resource, land, water or rural object or actor'
            + {'9A': ', nor a vulnerable group whose rights or justice it protects',
               '9O': ', nor a social-protection or equity-targeted finance mechanism'}.get(code, '')
            + f'; {code} requires that link and a section heading cannot supply it.')


def scope_gate(pipeline, decision, item, *, source_id):
    """v5 fix A: exclude an included Inclusive Policies or Data Other decision that has no agrifood nexus."""
    if decision.validated_outcome == MatchOutcome.EXCLUDE or not decision.roadmap_action_number:
        return decision
    reason = scope_failure(decision.roadmap_action_number, item)
    if reason is None:
        return decision
    gated = decision.model_copy(update={
        'decision': ReviewDecision.REJECT, 'validated_outcome': MatchOutcome.EXCLUDE,
        'roadmap_action_number': None, 'second_roadmap_action_number': None,
        'failed_gates': [*decision.failed_gates, 'G13: agrifood nexus (recall-balance-v5 scope gate)'],
        'error_codes': list(dict.fromkeys([*decision.error_codes, ErrorCode.MISSING_QUALIFIER])),
        'explanation': f'Scope gate: {reason} Previously {decision.roadmap_action_number} '
                       f'({decision.validated_outcome.value}). {decision.explanation}'.strip()})
    log = getattr(pipeline, '_audit', None)
    if callable(log):
        log().log_event(pipeline_stage=getattr(pipeline, '_workflow_context', {}).get('workflow_stage', 'mapping'),
            event_type='SCOPE_GATE_EXCLUDED', status='NORMALIZED', source_id=source_id,
            candidate_ids=[decision.candidate_id], page_ids=list(item.get('source_unit_ids', [])),
            summary=f'Excluded {decision.roadmap_action_number}: no agrifood nexus in the measure itself.',
            payload={'version': VERSION, 'reason': reason, 'before': decision.model_dump(mode='json'),
                     'after': gated.model_dump(mode='json')})
    return gated


_SERVICE_PARTNERSHIP = re.compile(r'\b(?:public[-– ]+private partnerships?|ppps?)\b')
_WATER_SERVICE = re.compile(r'\b(?:water and sanitation|sanitation and water)(?: service| deliver| suppl|\b)')
_WATER_SERVICE_NEXUS = re.compile(
    r'\b(?:water resource management|watershed management|catchment management|'
    r'irrigation|rainwater harvest\w*|water storage|groundwater recharge|agricultural water|'
    r'rural (?:water|sanitation)|(?:for|to|in) (?:the )?(?:rural|pastoral|farming) '
    r'(?:communities|areas|districts|households|villages)|(?:for|to|in) (?:the )?'
    r'(?:rural and urban|urban and rural) (?:communities|areas|districts|households)|'
    r'(?:for|to) (?:farmers|livestock|agriculture))\b')
_NEGATED_SCOPE = re.compile(r'\b(?:not|never|without|outside|excluding|unrelated to)\b[^.;]{0,16}$')


def plan_water_scope_gate(pipeline, decision, item, *, source_id):
    """Require an affirmative local purpose for water-service PPPs under 6O."""
    links = decision.roadmap_action_number, decision.second_roadmap_action_number
    if decision.validated_outcome == MatchOutcome.EXCLUDE or '6O' not in links:
        return decision
    wording = _normalise(' '.join(str(item.get(key) or '') for key in (
        'policy_action', 'atomic_measure', 'target_description', 'target')))
    quote = str(item.get('evidence_quote') or '')
    measures = [_normalise(part) for part in re.split(r'[.;]|\n\s*\n', quote)]
    services = [part for part in measures if _SERVICE_PARTNERSHIP.search(part) and _WATER_SERVICE.search(part)]
    if not (_SERVICE_PARTNERSHIP.search(wording) and _WATER_SERVICE.search(wording)
            or services and _WATER_SERVICE.search(wording)):
        return decision
    table = item.get('source_table_commitment') or {}
    # The builder supplies only verified same-row table context and bound
    # legislative clauses. General page and document keywords cannot qualify.
    evidence = _normalise(' '.join((*services, _verified_clause_context(item),
        str(table.get('activity', '')), str(table.get('indicator', '')))))
    if any(not _NEGATED_SCOPE.search(evidence[:match.start()])
           for match in _WATER_SERVICE_NEXUS.finditer(evidence)):
        return decision
    reason = ('Water and sanitation service partnership lacks affirmative source evidence of a qualifying '
              'water-resource, agricultural or rural purpose for 6O.')
    approved = next((link for link in links if link and link != '6O'), None)
    updates = {
        'roadmap_action_number': approved, 'second_roadmap_action_number': None,
        'explanation': f'{reason} Retained the separately validated {approved} linkage.' if approved else reason,
    }
    if not approved:
        updates.update(decision=ReviewDecision.REJECT, validated_outcome=MatchOutcome.EXCLUDE,
            failed_gates=[*decision.failed_gates, 'G13: affirmative water-service scope for 6O'],
            error_codes=list(dict.fromkeys([*decision.error_codes, ErrorCode.MISSING_QUALIFIER])))
    result = decision.model_copy(update=updates)
    pipeline._audit().log_event(pipeline_stage=getattr(pipeline, '_workflow_context', {}).get('workflow_stage', 'mapping'),
        event_type='WATER_SERVICE_SCOPE_CHECK', status='NORMALIZED', source_id=source_id,
        candidate_ids=[decision.candidate_id], page_ids=list(item.get('source_unit_ids', [])),
        summary=reason, payload={'before': decision.model_dump(mode='json'), 'after': result.model_dump(mode='json')})
    return result


EXTRACTION_SUPPLEMENT = '''Recall-balance extraction rules (recall-balance-v5):
- Discovery stays recall-first. Keep every plausible measure on land, water, agriculture, food, rural or
  pastoral communities, education access, social protection, equity or rights as a Pending candidate,
  even when its Roadmap fit is uncertain; Roadmap fit and the agrifood-nexus test are decided in
  matching, not here. WRONG_OBJECT and WRONG_OUTCOME are not discovery reasons for such measures. Reject
  at discovery only text that is clearly outside all ten domains (for example tourism, business process
  outsourcing, banking, housing construction, electoral or general public-service reform).
- Prose lists: when a sentence lists several commitments ("including: ...; ...; ..." or bullets), screen
  every listed item and record each plausible item as its own candidate.
- One mechanism per candidate: a flagship that names two facilities or instruments with different
  purposes (for example disease-free zones and processing facilities) is two candidates.
- Status: decide implementation status from the document as a whole. An adopted national vision, plan
  or strategy with scheduled projects uses "Approved measure. Implementation is planned or pending.";
  a Bill or draft uses "Proposal only. Adoption or commencement is unverified."'''

TARGET_SUPPLEMENT = '''Recall-balance target rules (recall-balance-v5):
- A count, range or quantity inside an action sentence (for example "4-5 Disease Free Zones",
  "at least 10 wholesale hubs") is also a target candidate; record it even when the action is
  extracted separately.
- target_context: use "... target value" for counts and endpoints; use "... from the baseline" only
  when the source states a baseline or an amount added to or removed from an existing stock
  ("additional", "more", "increase by", "currently uncultivated").'''


def _wording(item):
    return str(item.get('policy_action') or item.get('target_description') or '')


def instrument_only_exclusion(decision):
    return (decision.candidate_type == CandidateType.ACTION
            and decision.validated_outcome == MatchOutcome.EXCLUDE
            and set(decision.error_codes) == {ErrorCode.WRONG_INSTRUMENT})


def keep_linkage(first, original):
    """Fix 2: Agent 3's linkage survives an objection that concerns only the instrument."""
    if original.validated_outcome == MatchOutcome.EXCLUDE or not original.roadmap_action_number:
        return None
    return first.model_copy(update={
        'decision': ReviewDecision.REVISE, 'validated_outcome': original.validated_outcome,
        'roadmap_action_number': original.roadmap_action_number,
        'second_roadmap_action_number': original.second_roadmap_action_number,
        'failed_gates': ['G6'], 'error_codes': [ErrorCode.WRONG_INSTRUMENT],
        'explanation': first.explanation + ' Only the instrument label was contested, so the Roadmap '
                       'linkage is kept and the label is checked separately.'})


def near_miss(item):
    """Agent 3 found the intervention and object for some option; only outcome-type tests failed.

    Unknown (no recorded assessments) counts as a near miss, so nothing is skipped silently.
    """
    options = (item.get('initial_match_decision') or {}).get('evaluated_options') or []
    return not options or any(option.get('intervention_match') is True and option.get('object_match') is True
                              for option in options)


def challenge_eligible(first, original, item):
    codes = set(first.error_codes)
    return (near_miss(item) and first.validated_outcome == MatchOutcome.EXCLUDE
            and original.validated_outcome == MatchOutcome.EXCLUDE
            and bool(codes) and codes <= CHALLENGE_CODES
            and not item.get('match_review_unresolved')
            and bool(item.get('roadmap_options'))
            and not ADMINISTRATIVE.search(_wording(item)))


def challenge_exclusion(pipeline, item, first, control, *, source_id, unit_lookup):
    """Fix 1: one independent inclusion challenge, then a blind tie-break if it disagrees."""
    from types import SimpleNamespace
    from policy_mapping_v2.core.agents import ResultValidationAgent
    from policy_mapping_v2.core.schemas import PolicyActionCandidate
    from policy_mapping_v2.matching.automatic_review import RULES as REVIEW_RULES, PositionVote, position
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

    log = pipeline._audit()
    cid = first.candidate_id
    catalog = {row['roadmap_action_number']: row for row in pipeline._workflow_context.get('roadmap_snapshot', [])}
    separate = independent_instrument_enabled(pipeline)
    allow_instrument = False
    if separate and item['candidate_type'] == CandidateType.ACTION.value:
        candidate = PolicyActionCandidate.model_validate(
            {key: item[key] for key in PolicyActionCandidate.model_fields if key in item})
        allow_instrument = _source_verified(candidate, SimpleNamespace(unit_lookup=unit_lookup))
    ticket = RecoveryTicket(candidate_id=cid, candidate_type=item['candidate_type'], source_id=source_id,
        source_unit_ids=tuple(item.get('source_unit_ids', [])), triggers=('INCLUSION_CHALLENGE',),
        fingerprint=digest(item), original_candidate=item, original_match=item.get('initial_match_decision', {}),
        original_validation=first.model_dump(mode='json'), original_payload=item,
        allow_instrument_repair=allow_instrument, priority=0)
    # Earlier judgments are withheld so the challenge is independent.
    body = {key: value for key, value in item.items()
            if key not in {'initial_match_decision', 'previous_validation'}}
    body['instrument_correction_allowed'] = allow_instrument
    audit = {'source_id': source_id, 'candidate_ids': [cid], 'page_ids': list(item.get('source_unit_ids', [])),
             'review_policy_version': VERSION}
    agent = pipeline._new_agent(ResultValidationAgent, prompt_name='mapping_validation',
        model=pipeline.models.agent_5_model, reasoning_effort=pipeline.models.agent_5_reasoning,
        api_key=pipeline.api_key, audit_logger=log)

    def record(event, status, summary, **payload):
        log.log_event(pipeline_stage=pipeline._workflow_context.get('workflow_stage', 'mapping'), event_type=event,
            status=status, source_id=source_id, candidate_ids=[cid], page_ids=audit['page_ids'], summary=summary,
            payload={'version': VERSION, 'first_validation': first.model_dump(mode='json'), **payload})

    try:
        reply = agent.structured_call(input_items=build_candidate_context(source_id=source_id, candidates=[body],
            unit_lookup=unit_lookup, task_text=REVIEW_RULES + '\n\n' + CRITERIA_RULES + '\n\n' + CHALLENGE_TASK),
            output_model=ExclusionReview,
            audit_context={'pipeline_stage': 'agent_5_inclusion_challenge', 'review_number': 2, **audit})
        reply = ExclusionReview.model_validate(reply.model_dump(mode='json'))
        challenger = validate_review(reply, ticket, catalog, separate_instrument=separate,
                                     lenient_instrument=True).decision
    except Exception as exc:
        record('INCLUSION_CHALLENGE_FAILED', 'WARNING',
               'The inclusion challenge failed validation or transport; the agreed exclusion is kept.', error=str(exc))
        control['inclusion_challenge'] = 'FAILED'
        return first
    if position(challenger)[0] == 'EXCLUDE':
        control['inclusion_challenge'] = 'EXCLUSION_CONFIRMED'
        record('INCLUSION_CHALLENGE_CONFIRMED', 'COMPLETE', 'An independent challenge confirmed the exclusion.',
               challenge=challenger.model_dump(mode='json'))
        return first
    choices = {'MATCH': challenger, 'REVIEW': first}
    try:
        vote = agent.structured_call(input_items=build_candidate_context(source_id=source_id,
            candidates=[{**body, 'independent_review_number': 3, 'controlled_positions': {
                key: value.model_dump(mode='json') for key, value in choices.items()}}],
            unit_lookup=unit_lookup, task_text=REVIEW_RULES + '\n' + TIE_BREAK_TASK),
            output_model=PositionVote,
            audit_context={'pipeline_stage': 'agent_5_inclusion_challenge', 'review_number': 3, **audit})
        winner = vote.selected_position
    except Exception as exc:
        record('INCLUSION_CHALLENGE_FAILED', 'WARNING',
               'The tie-break ballot failed; the agreed exclusion is kept.', error=str(exc),
               challenge=challenger.model_dump(mode='json'))
        control['inclusion_challenge'] = 'FAILED'
        return first
    ballots = [{'review': 1, 'selected_position': 'REVIEW'}, {'review': 2, 'selected_position': 'MATCH'},
               {'review': 3, **vote.model_dump(mode='json')}]
    result = choices[winner].model_copy(deep=True)
    if winner == 'MATCH' and allow_instrument and (
            ErrorCode.WRONG_INSTRUMENT in result.error_codes or reply.corrected_instrument_type):
        overrides = pipeline.__dict__.setdefault('_mapping_instrument_overrides', {})
        _accept(reply, ticket, {cid: deepcopy(item)}, {}, overrides, separate_instrument=True, lenient=True)
    control['inclusion_challenge'] = 'INCLUDED' if winner == 'MATCH' else 'EXCLUSION_UPHELD'
    control['automatic_majority_resolved'] = True
    control['criteria_evaluated_numbers'] = sorted(set(control.get('criteria_evaluated_numbers', [])) |
        {code for code in (result.roadmap_action_number, result.second_roadmap_action_number) if code})
    record('INCLUSION_CHALLENGE_MAJORITY', 'COMPLETE', 'Agent 5 settled the inclusion challenge by majority.',
           ballots=ballots, winner=winner, positions={k: v.model_dump(mode='json') for k, v in choices.items()},
           final_decision=result.model_dump(mode='json'))
    return result


def _tokens(text):
    return set(re.findall(r'[a-z0-9]+', str(text).casefold()))


def near_duplicate(draft, candidates, *, threshold=0.85):
    """Fix 7: an action draft whose quote restates an existing candidate's clause on the same page.

    Targets keep the exact-match rule because their values and units matter. A
    lettered child of a larger quote has low overlap and is never dropped here.
    """
    if not hasattr(draft, 'policy_action'):
        return None
    words = _tokens(draft.evidence_quote)
    if len(words) < 6:
        return None
    for candidate in candidates:
        if not hasattr(candidate, 'policy_action') or not set(draft.source_unit_ids) & set(candidate.source_unit_ids):
            continue
        other = _tokens(candidate.evidence_quote)
        if other and len(words & other) / len(words | other) >= threshold:
            return candidate
    return None
