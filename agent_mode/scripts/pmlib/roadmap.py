"""Roadmap criteria lookup, comparison options and the deterministic recall-balance-v5 gates.

recall_routes, scope_failure and water_scope_failure are ports of matching/recall_balance.py
(recall-balance-v5) from the paper-baseline workflow, so the same comparisons are offered and the same
agrifood-nexus checks run on every final decision.
"""
import json
import math
import os
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

REF = Path(__file__).resolve().parents[2] / 'references' / 'roadmap_criteria.json'
OTHER_BY_DOMAIN = {'Data': '0L', 'Livestock': '1J', 'Fisheries and Aquaculture': '2J', 'Crops': '3N',
                   'Enabling Healthy Diets for All': '4K', 'Forests and Wetlands': '5N', 'Soil and Water': '6O',
                   'Food Loss and Waste': '7J', 'Clean Energy': '8R', 'Inclusive Policies': '9O'}


@lru_cache(maxsize=1)
def criteria():
    data = json.loads(REF.read_text(encoding='utf-8'))
    actions = {a['roadmap_action_number']: a for a in data['actions']}
    rules = [a['minimum_match_rule'] for a in data['actions']]
    prefix = os.path.commonprefix(rules)
    prefix = prefix[:prefix.rfind('.') + 1]
    return data, actions, prefix


def actions():
    return criteria()[1]


def get(code):
    return actions().get(str(code).strip().upper())


def is_other(code):
    a = get(code)
    return bool(a and a['domain_other_action'])


def domain_of(code):
    a = get(code)
    return a['domain'] if a else None


def general_rules_text():
    data, acts, prefix = criteria()
    low = next(iter(acts.values()))['low_alignment_rule']
    return ('General rule for every Action (minimum match rule): ' + prefix + '\n'
            'Low alignment rule for every Action: ' + low)


def _join(values):
    return '; '.join(values) if values else 'none'


def show(code):
    a = get(code)
    if not a:
        return f'--- {code}: no such Roadmap Action'
    _, _, prefix = criteria()
    tail = a['minimum_match_rule'][len(prefix):].strip()
    lines = [f"--- {a['roadmap_action_number']} | {a['domain']} | {a['roadmap_action_in_brief']}"
             + ('  [domain Other]' if a['domain_other_action'] else ''),
             'Full description: ' + a['full_description'],
             'Qualifying interventions (alternative pathways): ' + _join(a['interventions']),
             'Required object: ' + _join(a['required_object']),
             'Required outcomes: ' + _join(a['required_outcomes']),
             'Mandatory qualifiers: ' + _join(a['mandatory_qualifiers']),
             'Disqualifiers: ' + _join(a['disqualifiers']),
             'Actors or beneficiaries: ' + _join(a['relevant_actors_or_beneficiaries']),
             f"Scale ({a['scale_requirement']}): " + _join(a['scale']),
             'Commonly confused with: ' + _join(a['commonly_confused_with'])]
    if tail:
        lines.append('Action-specific reading: ' + tail)
    spec = a.get('matching_logic_specific') or {}
    if spec.get('specific_action_range_test_required'):
        lines.append('Before using this Other Action, test the specific Actions '
                     + spec['specific_action_range_test_required'] + ' and record why each relevant one fails.')
    return '\n'.join(lines)


def compact_index():
    """All 129 Actions on one line each (code and title), grouped by domain."""
    out, current = [], None
    for code, a in actions().items():
        if a['domain'] != current:
            current = a['domain']
            out.append(f'[{current}]')
        out.append(f"{code} {a['roadmap_action_in_brief']}" + (' (Other)' if a['domain_other_action'] else ''))
    return out


def index_lines(domain=None):
    out = []
    for code, a in actions().items():
        if domain and a['domain'] != domain:
            continue
        hint = ', '.join(a['interventions'][:4])
        out.append(f"{code} | {a['domain']} | {a['roadmap_action_in_brief']} | e.g. {hint}")
    return out


# ------------------------------------------------------------------ lexical shortlist
_WORD = re.compile(r'[a-z]{3,}')
_STOP = set('the and for with that this from into such other their its are was were will shall have has not any '
            'all each which within under over between more less than also can may must should be by of to in on '
            'or as at an a is it'.split())


def _tokens(text):
    return [w[:7] for w in _WORD.findall(str(text).casefold()) if w not in _STOP]


@lru_cache(maxsize=1)
def _vectors():
    docs = {}
    for code, a in actions().items():
        text = ' '.join([a['roadmap_action_in_brief'], a['full_description'], ' '.join(a['interventions']) * 2,
                         ' '.join(a['required_object']) * 2, ' '.join(a['required_outcomes'])])
        docs[code] = Counter(_tokens(text))
    df = Counter(t for c in docs.values() for t in c)
    n = len(docs)
    idf = {t: math.log(1 + n / d) for t, d in df.items()}
    vecs = {}
    for code, c in docs.items():
        v = {t: (1 + math.log(f)) * idf[t] for t, f in c.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        vecs[code] = {t: x / norm for t, x in v.items()}
    return vecs, idf


def similar(text, k=4, domain=None, only_domain=None, exclude_domain=None):
    vecs, idf = _vectors()
    c = Counter(_tokens(text))
    q = {t: (1 + math.log(f)) * idf.get(t, 0) for t, f in c.items()}
    norm = math.sqrt(sum(x * x for x in q.values())) or 1
    scores = []
    for code, v in vecs.items():
        dom = actions()[code]['domain']
        if (only_domain and dom != only_domain) or (exclude_domain and dom == exclude_domain):
            continue
        s = sum(q[t] * v.get(t, 0) for t in q) / norm
        if domain and actions()[code]['domain'] == domain:
            s *= 1.3
        if actions()[code]['domain_other_action']:
            s *= 0.6
        scores.append((s, code))
    scores.sort(reverse=True)
    return [code for s, code in scores[:k] if s > 0]


# ------------------------------------------------------------------ recall-balance-v5 routing (ported)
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
_SECTOR_HOME = {'Livestock': '1J', 'Fisheries and Aquaculture': '2C', 'Crops': '3N', 'Forests and Wetlands': '5N',
                'Soil and Water': '6O', 'Food Loss and Waste': '7J', 'Clean Energy': '8R',
                'Enabling Healthy Diets for All': '4K'}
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
    return [d for d, terms in SECTOR_TERMS.items() if any(re.search(r'\b' + re.escape(t), text) for t in terms)]


def recall_routes(text):
    """Roadmap codes a measure must be compared with, by mechanism family and sector (recall-balance-v5)."""
    text = _normalise(text)
    found = set(sectors(text))
    has = {name: bool(p.search(text)) for name, p in _PATTERNS.items()}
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
        codes += [_SECTOR_HOME[d] for d in found]
    if has['market'] and (has['producer'] or found & {'Crops', 'Livestock', 'Fisheries and Aquaculture'}):
        codes += ['3L', '3N', *(['1J'] if 'Livestock' in found else []),
                  *(['2J'] if 'Fisheries and Aquaculture' in found else [])]
    elif has['producer'] or 'Crops' in found and has['general_agriculture']:
        codes += ['3N', *(['1J'] if 'Livestock' in found else [])]
    if has['land_plan']:
        codes += ['6O', '0H', '6M']
    return list(dict.fromkeys(codes))


# ------------------------------------------------------------------ recall-balance-v5 scope gates (ported)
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
    return any(re.search(r'\b' + re.escape(t), text) for t in terms)


def nexus_terms():
    generic = {'energy', 'electrif'}
    return tuple(dict.fromkeys(t for terms in SECTOR_TERMS.values() for t in terms if t not in generic)) + _NEXUS_EXTRA


def _sector_in_compact(text):
    compact = re.sub(r'[^a-z]', '', text.casefold())
    return any(len(t) >= 6 and re.sub(r'[^a-z]', '', t) in compact for t in nexus_terms())


def scope_failure(code, measure_text, document_title='', governing_clause=''):
    """Reason a code fails the agrifood-nexus gate for this measure, or None (recall-balance-v5, fix A).

    measure_text: the measure itself (description, quote, beneficiaries). A sector-named document title
    ("The Livestock Bill, 2024") or a governing clause of a law may supply the link; a plan's section heading
    never does.
    """
    if code not in SCOPE_GATED:
        return None
    text = _normalise(measure_text)
    if _has(text, nexus_terms()):
        return None
    for extra in (governing_clause, document_title):
        if extra and (_has(_normalise(extra), nexus_terms()) or _sector_in_compact(extra)):
            return None
    if code == '9A' and _has(text, _VULNERABLE):
        return None
    if code == '9O' and (_has(text, _SOCIAL_PROTECTION) or (
            _has(text, _INCLUSIVE_FINANCE) and _has(text, _VULNERABLE + _EQUITY))):
        return None
    return ('The measure names no agrifood, food, natural-resource, land, water or rural object or actor'
            + {'9A': ', nor a vulnerable group whose rights or justice it protects',
               '9O': ', nor a social-protection or equity-targeted finance mechanism'}.get(code, '')
            + f'; {code} requires that link and a section heading cannot supply it.')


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


def water_scope_failure(code, wording, quote):
    """6O water-and-sanitation service partnerships need an affirmative rural/agricultural purpose (plan gate)."""
    if code != '6O':
        return None
    wording = _normalise(wording)
    measures = [_normalise(part) for part in re.split(r'[.;]|\n\s*\n', quote or '')]
    services = [p for p in measures if _SERVICE_PARTNERSHIP.search(p) and _WATER_SERVICE.search(p)]
    if not (_SERVICE_PARTNERSHIP.search(wording) and _WATER_SERVICE.search(wording)
            or services and _WATER_SERVICE.search(wording)):
        return None
    evidence = _normalise(' '.join(services))
    if any(not _NEGATED_SCOPE.search(evidence[:m.start()]) for m in _WATER_SERVICE_NEXUS.finditer(evidence)):
        return None
    return ('Water and sanitation service partnership lacks affirmative source evidence of a qualifying '
            'water-resource, agricultural or rural purpose for 6O.')


CHALLENGE_CODES = frozenset({'WRONG_OUTCOME', 'WRONG_MECHANISM', 'WRONG_OBJECT', 'WRONG_INSTRUMENT',
                             'MISSING_QUALIFIER', 'BETTER_ACTION_EXISTS', 'WRONG_SCALE'})
ADMINISTRATIVE = re.compile(
    r'\b(?:sue|sued|suing|body corporate|common seal|perpetual succession|contracts?|'
    r'(?:movable|immovable) property|borrow\w*|loans?|overdraft|annual (?:budget|estimates)|'
    r'accounts?|audit\w*|financial year|remuneration|salar(?:y|ies)|allowances?|pensions?|'
    r'recruit\w*|senior management|staff\w*|organi[sz]ational structure|corporate image|'
    r'headquarters|quorum|meetings? of the board|chairperson|vice-chairperson|vacanc\w*|'
    r'term of office|gifts?|donations?|investment of (?:surplus )?funds|seal of the|bank accounts?|'
    r'capital and recurrent expenditure|reserves of the|assets of the)\b', re.I)
