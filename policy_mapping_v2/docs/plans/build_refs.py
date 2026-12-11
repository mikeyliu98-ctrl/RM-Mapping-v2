"""Build the skill's reference files verbatim from the paper run's frozen profile.

Source: ../archive/policy_mapping/paper_runs_2026-11-26/runs/2026-11-26_20-44-24_gpt-6-luna+docling-local/profile/ (moved from outputs/ on 11 Dec 2026) (profile contextual_v2_8_recall_balance).
Only two kinds of text are dropped: the "System audit logging and traceability (non-analytical)" sections and the
"[TABLE] Status. Human-readable operational rulebook v2.7 ... [/TABLE]" boilerplate. Shared supplement paragraphs
that appear in several agent files are included once per reference file, in profile order.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

PROF = Path(sys.argv[1])
OUT = Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)

profile_md = (PROF / 'profile.md').read_text()
data = yaml.safe_load(re.search(r"```yaml\n(.*?)\n```", profile_md, re.S).group(1))
SHA = data['sha256']
PROFILE_ID = data['profile_id']


def load(name):
    return (PROF / f'{name}.txt').read_text()


def split(text):
    """Return (title_lines, sections, supplement_paragraphs)."""
    i = text.index('\n\n\nMatching Criteria v2.8 operating supplement')
    core, sup = text[:i], text[i + 3:]
    paras = [p.strip() for p in re.split(r'\n\s*\n', sup) if p.strip()]
    lines = core.split('\n')
    title = []
    while lines and not lines[0].startswith('[TABLE]') and not lines[0].startswith('# '):
        title.append(lines.pop(0))
    body = '\n'.join(lines)
    # drop boilerplate tables before the first section
    first = body.index('\n# ')
    body = body[first + 1:]
    sections = re.split(r'\n(?=# )', body)
    return title, sections, paras


def clean_section(sec):
    out = []
    for line in sec.split('\n'):
        if line.strip() in ('[TABLE]', '[/TABLE]'):
            continue
        out.append(line)
    sec = '\n'.join(out).strip()
    # demote headings two levels so they sit under the agent heading
    sec = re.sub(r'^(#+) ', lambda m: '#' * (len(m.group(1)) + 2) + ' ', sec, flags=re.M)
    return sec


def is_audit(sec):
    return 'System audit logging and traceability' in sec.split('\n')[0]


def core_sections(name, skip_titles=()):
    title, sections, _ = split(load(name))
    keep = []
    for sec in sections:
        head = sec.split('\n')[0]
        if is_audit(sec) or any(t in head for t in skip_titles):
            continue
        keep.append(clean_section(sec))
    return title, keep


def supplements(names):
    seen, out = set(), []
    for n in names:
        for p in split(load(n))[2]:
            if p not in seen:
                seen.add(p)
                out.append(p)
    return out


HEADER = """<!-- Generated from the paper-baseline profile {pid} (sha256 {sha}), frozen in run
2026-11-26_20-44-24. Agent text is verbatim except: system-audit-logging sections and the v2.7 status
boilerplate are omitted, and shared supplement paragraphs appear once. Do not edit by hand. -->

"""

GLOSSARY = """## How these rules map onto this skill

These are the rules the workflow's agents were given. In this skill you play each agent in turn, and the
skill's script (`pm.py`) plays the "orchestrator", "controller", "pipeline" and "Python" that the rules mention:

- "assigned pages", "chunk", "batch": the pages `pm.py show` prints for the current batch.
- "page_ids", "source_unit_ids", "locator": the PDF page number (and clause or printed page) you record.
- "Python completes quotes from the locked text" / quote checks: `pm.py add` checks every quote against the
  page text and stores the exact source wording.
- "supplied options", "supplied criteria", "full Roadmap description": what `pm.py options` prints. Use
  `pm.py roadmap --show CODE` for any other Action you want to compare.
- "source_clause_context", "governing_mandate", "verified_prose_evidence", "operative_mechanisms",
  "same_activity_kpis": the context lines `pm.py` prints around each quote. Use them the way the rules say.
- "terminology service", FAOTERM, AGROVOC: not available here. Interpret terms from the same document; record
  any material terminology point in the candidate's `note`.
- "human review": never route to human review. Decide, and give the reason.
- Field names such as `evidence_span`, `proposed_policy_action`, `atomic_measure`, `candidate_status` describe
  what the workflow stored; the JSON fields you write are listed in SKILL.md.

"""

# ---------------------------------------------------------------- extraction (Agents 1 and 2)
t1, a1 = core_sections('action_extraction')
t2, a2 = core_sections('target_extraction')
shared = set(a1)
a2_unique = [s for s in a2 if s not in shared]
doc = [HEADER.format(pid=PROFILE_ID, sha=SHA), '# Extraction rules: Agents 1 and 2 (paper baseline)\n', GLOSSARY,
       '## Agent 1: ' + ' / '.join(t1[1:]) + '\n', '\n\n'.join(a1),
       '\n\n## Agent 2: ' + ' / '.join(t2[1:]) + '\n',
       '(Agent 2 shares the operating principles, terminology rules and approved domains above.)\n\n',
       '\n\n'.join(a2_unique),
       '\n\n## Supplements that apply to Agents 1 and 2\n\n',
       'The workflow appended these supplements to the agents\' instructions. Where they conflict with the '
       'rulebook above, the supplement takes precedence (each says so).\n\n',
       '\n\n'.join(supplements(['action_extraction', 'target_extraction']))]
(OUT / 'rules_extraction.md').write_text(''.join(doc) + '\n')

# ---------------------------------------------------------------- matching (Agents 3 and 4)
t3, m3 = core_sections('action_matching')
t4, m4 = core_sections('target_matching')
m4_unique = [s for s in m4 if s not in set(m3)]
doc = [HEADER.format(pid=PROFILE_ID, sha=SHA), '# Matching rules: Agents 3 and 4 (paper baseline)\n', GLOSSARY,
       '## Agent 3: ' + ' / '.join(t3[1:]) + '\n', '\n\n'.join(m3),
       '\n\n## Agent 4: ' + ' / '.join(t4[1:]) + '\n',
       '(Agent 4 shares the operating principles, terminology rules and approved domains above.)\n\n',
       '\n\n'.join(m4_unique),
       '\n\n## Supplements that apply to Agents 3 and 4\n\n',
       'The workflow appended these supplements to the agents\' instructions. Where they conflict with the '
       'rulebook above, the supplement takes precedence (each says so).\n\n',
       '\n\n'.join(supplements(['action_matching', 'target_matching']))]
(OUT / 'rules_matching.md').write_text(''.join(doc) + '\n')

# ---------------------------------------------------------------- validation (Agent 5)
t5, v5 = core_sections('mapping_validation')
doc = [HEADER.format(pid=PROFILE_ID, sha=SHA), '# Validation rules: Agent 5 (paper baseline)\n', GLOSSARY,
       '## Agent 5: ' + ' / '.join(t5[1:]) + '\n', '\n\n'.join(v5),
       '\n\n## Supplements that apply to Agent 5 validation\n\n',
       '\n\n'.join(supplements(['mapping_validation'])),
       '\n\n## Second look at exclusions (inclusion challenge and focused exclusion review)\n\n',
       'The workflow gave these two texts to the independent reviews of excluded candidates.\n\n',
       '### Inclusion challenge (recall-balance-v5)\n\n', data['inclusion_challenge_instructions'].strip(),
       '\n\n### Focused exclusion review (targeted-exclusion-recovery-4)\n\n',
       data['exclusion_recovery_instructions'].strip()]
(OUT / 'rules_validation.md').write_text(''.join(doc) + '\n')

# ---------------------------------------------------------------- omission audit (Agent 5)
t6, o5 = core_sections('omission_audit', skip_titles=('Validation-mode principles', 'Row-level adversarial',
                                                      'Mapping validation framework', 'Validation output contract'))
doc = [HEADER.format(pid=PROFILE_ID, sha=SHA), '# Omission audit and zero-row rules: Agent 5 (paper baseline)\n',
       GLOSSARY, '## Agent 5: ' + ' / '.join(t6[1:]) + '\n',
       '(The row-validation sections of this rulebook are in rules_validation.md.)\n\n', '\n\n'.join(o5),
       '\n\n## Supplements that apply to the omission audit\n\n',
       '\n\n'.join(supplements(['omission_audit']))]
(OUT / 'rules_omission.md').write_text(''.join(doc) + '\n')

# ---------------------------------------------------------------- Roadmap criteria
roadmap = data['roadmap']
common = None
for a in roadmap:
    items = set((k, json.dumps(v)) for k, v in a['matching_logic'].items())
    common = items if common is None else common & items
common_keys = {k for k, _ in common}
actions = []
for a in roadmap:
    entry = {k: v for k, v in a.items() if k != 'matching_logic'}
    extra = {k: v for k, v in a['matching_logic'].items() if k not in common_keys}
    if extra:
        entry['matching_logic_specific'] = extra
    actions.append(entry)
criteria = {
    'source': f'{PROFILE_ID} (sha256 {SHA}), Roadmap Matching Criteria v2.8 with the workflow calibrations',
    'matching_logic_all_actions': {k: json.loads(v) for k, v in sorted(common)},
    'actions': actions,
}
(OUT / 'roadmap_criteria.json').write_text(json.dumps(criteria, indent=1, ensure_ascii=False) + '\n')

for f in sorted(OUT.iterdir()):
    print(f.name, f.stat().st_size, hashlib.sha256(f.read_bytes()).hexdigest()[:12])
