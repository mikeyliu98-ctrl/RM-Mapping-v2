"""Mechanical response repairs that never turn an exclusion into an inclusion."""

import re

from .table_routing import preserve_periods


VALIDATION_OUTPUTS = {
    'MappingValidationOutput', 'MappingShortlistRevalidationOutput',
    'MappingConflictArbitrationOutput',
}


def normalize_policy_response(value, output_model, *, scale_baselines=False):
    result, changes = preserve_periods(value)
    def normalize_years(node, path=''):
        if isinstance(node, list):
            for index, child in enumerate(node):
                normalize_years(child, f'{path}/{index}')
        elif isinstance(node, dict):
            for key, child in node.items():
                pointer = f'{path}/{key}'
                if key in {'year', 'by_when', 'baseline_year'} and isinstance(child, str):
                    match = re.fullmatch(r'\s*(\d{4})\s*([-–—/])\s*(\d{4})\s*', child)
                    if match:
                        separator = '-' if match[2] == '—' else match[2]
                        normalized = match[1] + separator + match[3]
                        if normalized != child:
                            node[key] = normalized
                            changes.append({'field': pointer, 'source_value': child,
                                'normalized_value': normalized, 'reason_code': 'YEAR_RANGE_FORMAT_NORMALIZED',
                                'reason': 'Remove separator whitespace; preserve both complete years and all source wording'})
                normalize_years(node[key], pointer)
    normalize_years(result)
    if scale_baselines:
        def scale(node, path=''):
            if isinstance(node,list):
                for i,item in enumerate(node):scale(item,f'{path}/{i}')
            elif isinstance(node,dict):
                baseline=node.get('baseline_value')
                is_target='target_description' in node or 'proposed_target_description' in node
                scaled_units=re.search(r'\b(?:million|billion)s?\b',str(node.get('units','')),re.I)
                if is_target and not scaled_units and isinstance(baseline,(float,int)) and not isinstance(baseline,bool):
                    quote=str(node.get('evidence_quote',node.get('evidence_span','')))
                    found=list(re.finditer(r'(?<![\d.])([\d,]+(?:\.\d+)?)\s*(million|billion)s?\b',quote,re.I))
                    same=[m for m in found if float(m[1].replace(',',''))==baseline]
                    # More than one scaled number leaves baseline attribution
                    # uncertain. Preserve it for source review, never guess.
                    if len(found)==len(same)==1 and baseline>=0:
                        normalized=baseline*(1000000 if same[0][2].lower()=='million' else 1000000000)
                        node['baseline_value']=normalized
                        note='Baseline magnitude normalized from explicit source wording: '+same[0][0]+'. Baseline population/quantity units remain distinct from percentage target units.'
                        notes=(str(node.get('audit_notes',''))+' '+note).strip()
                        if len(notes)<=2500:
                            node['audit_notes']=notes
                        changes.append({'field':path+'/baseline_value','source_value':baseline,
                            'normalized_value':normalized,'source_span':same[0][0],
                            'reason_code':'EXPLICIT_BASELINE_MULTIPLIER_NORMALIZED'})
                for key,item in node.items():scale(item,path+'/'+key)
        scale(result)
    if output_model.__name__ not in VALIDATION_OUTPUTS:
        return result, changes

    def visit(node, path=''):
        if isinstance(node, list):
            for index, child in enumerate(node):
                visit(child, f'{path}/{index}')
        elif isinstance(node, dict):
            # This is the precise invalid legacy case. Do not infer a rejection
            # from a conflicting APPROVE, or change any inclusion or explanation.
            if (node.get('candidate_id') and node.get('decision') == 'REJECT'
                    and node.get('validated_outcome') == 'EXCLUDE'
                    and node.get('roadmap_action_number')):
                for field in ('roadmap_action_number', 'second_roadmap_action_number'):
                    if node.get(field) is not None:
                        changes.append({'field': f'{path}/{field}',
                            'source_value': node[field], 'normalized_value': None,
                            'reason_code': 'EXCLUDED_LINKAGE_CLEARED',
                            'reason': 'Preserve explicit REJECT/EXCLUDE; excluded decisions cannot carry a Roadmap linkage'})
                        node[field] = None
            for key, child in node.items():
                visit(child, f'{path}/{key}')
    visit(result)
    return result, changes
