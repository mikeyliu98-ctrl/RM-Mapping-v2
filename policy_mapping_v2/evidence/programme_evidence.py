"""Bind related plan excerpts to the same physical page and original PDF."""

import re
from pathlib import Path

from policy_mapping_v2.core.deterministic_validator import original_evidence_part
from policy_mapping_v2.evidence.prose_evidence import unique_source_interval, unique_source_span
from policy_mapping_v2.evidence.table_routing import tables
from policy_mapping_v2.workflow.storage import digest, file_digest


VERSION = 'verified-programme-evidence-1'
_PUNCTUATION = str.maketrans({'‘': "'", '’': "'", '“': '"', '”': '"', '–': '-', '—': '-'})
_LINE_HYPHEN = re.compile(r'(?<=[^\W\d_])-\s*\n\s*(?=[a-z])')


def apply_profile(profile):
    profile['programme_evidence_version'] = VERSION
    wording = (
        'When source_clause_context includes verified_prose_evidence, review the operative excerpt and '
        'each separately verified linked excerpt together. Each excerpt keeps its own original location. '
        'An exact quote can name several components; assess the single governed component asserted by the '
        'candidate. Use source_correction=null when the supplied excerpts establish the unchanged measure. '
        'If additional evidence is required, cite only exact passages and keep the existing physical '
        'page assignment. For linked prose, separate excerpts with blank lines and retain their order. '
        'A verified locator does not determine Roadmap fit.'
    )
    for name in ('action_matching', 'target_matching', 'mapping_validation'):
        profile['instructions'][name] += '\n\n' + wording
    profile['exclusion_recovery_instructions'] += (
        '\n\n' + wording + ' A verified_fallback identifies a distinct comparison after a '
        'code-specific disqualifier. Assess that alternative against all its own criteria and disqualifiers.'
    )
    profile['instructions']['action_extraction'] += (
        '\n\nWhen splitting a package of commitments, retain the governing verb, beneficiaries, '
        'deliverables and stated purpose that apply to each resulting action. '
        'A distinct sibling purpose can support that sibling only.'
    )
    pathways = {
        '1J': (
            'Explicit infrastructure to process named livestock products or increase their domestic value addition '
            'can be a livestock value-chain contribution. Test the specific Actions first and require a direct '
            'livestock processing or value-addition mechanism. Generic export promotion and general industrial '
            'facilities remain outside this pathway. Assess the provisional financing label independently.'
        ),
        '0L': (
            'An explicit land-cover or land-use inventory is a land-resource data product. Compare it under '
            'Data Other when no specific Action passes. A plan title, generic mapping, or an unrelated data '
            'collection activity does not establish this pathway. A one-off inventory alone does not supply '
            'missing 0H monitoring or tenure qualifiers.'
        ),
    }
    for row in profile['roadmap']:
        if guidance := pathways.get(row['roadmap_action_number']):
            row['minimum_match_rule'] += f' Verified programme interpretation ({VERSION}). {guidance}'


class OriginalProse:
    def __init__(self, runtime):
        self.runtime = runtime
        self.pages = {}
        self._hash_checked = False

    def _page(self, unit):
        if unit.unit_id not in self.pages:
            path = getattr(self.runtime.snapshot, 'authoritative_pdf_path', None)
            if not path or not Path(path).is_file():
                return ''
            if not self._hash_checked:
                if file_digest(path) != self.runtime.record.authoritative_pdf_sha256:
                    raise ValueError('Original PDF changed before linked prose verification')
                self._hash_checked = True
            import pymupdf

            try:
                with pymupdf.open(path) as pdf:
                    self.pages[unit.unit_id] = pdf[unit.page_number - 1].get_text()
            except (OSError, RuntimeError, IndexError):
                self.pages[unit.unit_id] = ''
        return self.pages[unit.unit_id]

    @staticmethod
    def locked_interval(unit, quote):
        # The punctuation substitutions preserve indices into the locked page.
        return unique_source_interval(quote, unit.text) or unique_source_interval(
            quote.translate(_PUNCTUATION), unit.text.translate(_PUNCTUATION))

    def excerpt(self, unit, quote):
        extent = self.locked_interval(unit, quote)
        if not extent:
            return None
        exact = unit.text[slice(*extent)]
        native = self._page(unit)
        if unique_source_span(exact, native):
            method = 'original_pdf'
        elif unique_source_span(exact.translate(_PUNCTUATION).replace('\u00ad', ''),
                _LINE_HYPHEN.sub('', native.translate(_PUNCTUATION).replace('\u00ad', ''))):
            method = 'original_pdf_typography_and_line_breaks'
        else:
            return None
        return {'text': exact, 'start': extent[0], 'end': extent[1], 'method': method}

    def bundle(self, unit, candidate, supporting):
        if unit.metadata.get('table_image_primary') or tables(unit.metadata):
            return None
        primary = self.excerpt(unit, original_evidence_part(candidate.evidence_quote))
        linked = [self.excerpt(unit, quote) for quote in supporting]
        if not primary or any(excerpt is None for excerpt in linked):
            return None
        first = min(item['start'] for item in [primary, *linked])
        last = max(item['end'] for item in [primary, *linked])
        paragraph_boundary = unit.text.rfind('\n\n', 0, first)
        if any(item['start'] <= primary['start'] and item['end'] >= primary['end'] for item in linked):
            first = paragraph_boundary + 2 if paragraph_boundary >= 0 else 0
        return {'version': VERSION, 'page_id': unit.unit_id,
                'candidate_sha256': digest(candidate.model_dump(mode='json')),
                'source_pdf_sha256': self.runtime.record.authoritative_pdf_sha256,
                'primary': primary, 'linked': linked,
                'window': [first, last]}


def verify_programme_patch(candidate, patch, runtime, bundle):
    """Keep the approved measure and validate each requested excerpt in its bounded source."""
    if (not patch.supports_unchanged_description or patch.source_unit_ids != candidate.source_unit_ids
            or candidate.source_unit_ids != [bundle['page_id']]
            or bundle['candidate_sha256'] != digest(candidate.model_dump(mode='json'))
            or bundle['source_pdf_sha256'] != runtime.record.authoritative_pdf_sha256):
        raise ValueError('Programme citation does not belong to the same candidate and physical page')
    unit = runtime.unit_lookup[bundle['page_id']]
    first, last = bundle['window']
    source = OriginalProse(runtime)
    # A contiguous paragraph is preferred. Several paragraphs may be cited
    # separately when PDF layout or intervening text breaks continuity.
    complete = source.excerpt(unit, patch.evidence_quote)
    if complete:
        excerpts = [complete]
    else:
        excerpts = [source.excerpt(unit, part.strip()) for part in re.split(r'\n\s*\n', patch.evidence_quote)
                    if part.strip()]
    prior_end = first
    for excerpt in excerpts:
        if not excerpt or not prior_end <= excerpt['start'] < excerpt['end'] <= last:
            raise ValueError('Requested excerpt escapes the verified programme or is not verbatim')
        prior_end = excerpt['end']
    for required in [bundle['primary'], *bundle['linked']]:
        if not any(item['start'] <= required['start'] and item['end'] >= required['end'] for item in excerpts):
            raise ValueError('Requested excerpts must retain the bound measure and governing evidence')
    return {
        'evidence_quote': excerpts[0]['text'] if len(excerpts) == 1 else bundle['primary']['text'],
        'page_or_section': candidate.page_or_section,
    }, excerpts


def record_stage5_bundles(runtime, contexts, logger):
    proofs = {cid: context['verified_prose_evidence'] for cid, context in contexts.items()
              if context.get('verified_prose_evidence')}
    if proofs:
        logger.log_event(pipeline_stage='evidence', event_type='PROGRAMME_EXCERPTS_VERIFIED',
            status='PASSED', source_id=runtime.record.source_id, candidate_ids=list(proofs),
            summary='Verified the operative and linked programme excerpts separately against the original PDF.',
            payload={'version': VERSION, 'candidates': proofs})
