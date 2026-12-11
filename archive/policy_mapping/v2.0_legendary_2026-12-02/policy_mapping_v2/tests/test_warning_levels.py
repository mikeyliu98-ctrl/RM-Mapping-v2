"""Extraction notes carry a severity (extraction-warning-levels-1); wording from run 2026-11-26_09-25-31."""
import pytest

from policy_mapping_v2.extraction.importer import warning_level, warning_levels


@pytest.mark.parametrize('text,level', [
    ('Extraction is best available; zero omissions are not certified.', 'information'),
    ('PDF p. 6: Visual content retained as source image; no unprinted values estimated.', 'information'),
    ('PDF p. 2: Verified blank original page: no source text, drawings, images or rendered foreground content.', 'information'),
    ('PDF p. 9: Verified image-only page: Docling OCR and high-resolution local OCR detected no text lines; '
     'the source image is retained for visual review.', 'information'),
    ('PDF p. 12: Text quality: targeted source repair completed; document-wide completeness is not certified.', 'information'),
    ('Kenya Vision 2030.pdf: PDF p. 17: Text quality: column reading order repaired by reordering blocks; text unchanged.', 'information'),
    ('PDF p. 40: Docling table topology is model-derived; verify relationships against the original page.', 'review'),
    ('PDF p. 64: Low-confidence local OCR line requires source-image repair.', 'review'),
    ('PDF p. 64: Source-region repair rejected: Insufficient visual evidence that the region contains only '
     'incidental marks and no source content.', 'review'),
    ('PDF p. 64: extraction status partial', 'blocking'),
    ('PDF p. 64: Text quality: unresolved text retained with source image.', 'blocking'),
    ('PDF p. 9: Empty Docling conversion; visual source content remains unresolved.', 'blocking'),
    ('PDF p. 30: missing from extraction', 'blocking'),
    ('PDF p. 3: Some new wording nobody has classified yet.', 'review'),
])
def test_levels(text, level):
    assert warning_level(text) == level


def test_levels_partition_the_list():
    items = ['Extraction is best available; zero omissions are not certified.', 'PDF p. 64: extraction status partial',
             'PDF p. 40: Docling table topology is model-derived; verify relationships against the original page.']
    levels = warning_levels(items)
    assert [len(levels[k]) for k in ('blocking', 'review', 'information')] == [1, 1, 1]
