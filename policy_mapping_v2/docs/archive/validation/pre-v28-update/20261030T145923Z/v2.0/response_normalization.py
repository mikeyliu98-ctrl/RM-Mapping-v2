"""Mechanical response repairs that never turn an exclusion into an inclusion."""

import re

from .table_routing import preserve_periods


VALIDATION_OUTPUTS = {
    'MappingValidationOutput', 'MappingShortlistRevalidationOutput',
    'MappingConflictArbitrationOutput',
}


def normalize_policy_response(value, output_model):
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
