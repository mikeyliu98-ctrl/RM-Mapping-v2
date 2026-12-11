"""Read the domain and action sections of the bundled v2.8 Markdown criteria."""

import json
import re


LIST_FIELDS = {
    'Required object': 'required_object',
    'Qualifying interventions': 'interventions',
    'Required outcomes': 'required_outcomes',
    'Mandatory qualifiers': 'mandatory_qualifiers',
    'Disqualifiers': 'disqualifiers',
    'Relevant actors or beneficiaries': 'relevant_actors_or_beneficiaries',
    'Scale': 'scale',
    'Commonly confused with': 'commonly_confused_with',
}


def _sections(text, level):
    parts = re.split(rf'^{"#" * level} (.+)\n', text, flags=re.MULTILINE)
    sections = {key: body.strip('\n') for key, body in zip(parts[1::2], parts[2::2], strict=True)}
    if len(sections) != len(parts[1::2]):
        raise ValueError('Duplicate Roadmap heading')
    return parts[0].strip('\n'), sections


def _logic(text):
    header, separator, *rows = text.splitlines()
    if (header, separator) != ('| Setting | Value |', '| --- | --- |'):
        raise ValueError('Invalid Roadmap matching logic table')
    result = {}
    for row in rows:
        match = re.fullmatch(r'\| `([^`]+)` \| `([^`]+)` \|', row)
        if not match or match[1] in result:
            raise ValueError('Invalid or duplicate Roadmap matching setting')
        result[match[1]] = json.loads(match[2])
    return result


def _list(text):
    if text == '*No entries in the source.*':
        return []
    lines = text.splitlines()
    if not lines or any(not line.startswith('- ') for line in lines):
        raise ValueError('Invalid Roadmap criterion list')
    return [line[2:] for line in lines]


def read_roadmap_markdown(text):
    _, domains = _sections(text, 2)
    domains.pop('Contents')
    _, common = _sections(domains.pop('Shared matching rules'), 3)
    logic = _logic(common['Shared matching logic'])
    rows = []
    for domain, body in domains.items():
        _, entries = _sections(body, 3)
        for number, entry in entries.items():
            metadata, sections = _sections(entry, 4)
            title, _, scale, other = metadata.splitlines()
            if not (title.startswith('**') and title.endswith('**') and re.fullmatch(r'[0-9][A-Z]', number)):
                raise ValueError(f'Invalid Roadmap entry {number}')
            extra = _logic(sections['Additional matching logic'])
            scale_match = re.fullmatch(r'- \*\*Scale requirement\*\* · `([^`]+)`', scale)
            other_match = re.fullmatch(r'- \*\*Domain Other action\*\* · `(true|false)`', other)
            if not scale_match or not other_match or logic.keys() & extra.keys():
                raise ValueError(f'Invalid Roadmap matching metadata for {number}')
            row = {key: _list(sections[label]) for label, key in LIST_FIELDS.items()}
            row.update(roadmap_action_number=number, domain=domain, roadmap_action_in_brief=title[2:-2],
                       full_description=sections['Full description'], scale_requirement=scale_match[1],
                       domain_other_action=other_match[1] == 'true', matching_criteria_version='2.8',
                       minimum_match_rule=common['Minimum match rule'], low_alignment_rule=common['Low alignment rule'],
                       matching_logic={**logic, **extra})
            rows.append(row)
    return rows
