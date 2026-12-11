from copy import deepcopy

import pytest

from pdf_content_benchmark.scope_bindings import VERSION, INVENTORY_VERSION, source_context
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.visual_output_policy import picture_scope_assessment, picture_scope_consensus_issues
from .conftest import page
from .test_sentence_picture_scope import HASH, PIXELS, REF, sentinel, source


def bound_source():
    src = source()
    src['picture_scope_preparation'] = {'version':INVENTORY_VERSION,
        'source_hash_binding':VERSION, 'inventory_sha256':digest(src['picture_scope_candidates'])}
    return src


def test_source_owned_hash_does_not_change_raw_classification_or_diagnostic():
    src = bound_source(); raw = page(blocks=[sentinel(source_image_sha256='copied incorrectly')])
    before = deepcopy((raw,src))
    result = picture_scope_assessment(raw,src,picture_scope_input=source_context(src,PIXELS))
    assert result['flags'] == []
    value=result['decisions']['I1']
    assert value['source_image_sha256']==HASH and value['classification']=='incidental_text'
    assert value['source_hash_binding']['model_reported_sha256']=='copied incorrectly'
    assert value['source_hash_binding']['raw_diagnostic_changed'] is False
    assert result['diagnostic_blocks']==raw['blocks'] and (raw,src)==before


@pytest.mark.parametrize('version',['measured-picture-scope-inventory-v1','measured-picture-scope-inventory-v2'])
def test_saved_inventory_hash_checks_are_still_strict(version):
    src=bound_source();src['picture_scope_preparation']['version']=version
    result=picture_scope_assessment(page(blocks=[sentinel(source_image_sha256='bad')]),src,
        picture_scope_input={**PIXELS,'source_hash_binding':VERSION})
    assert 'picture_scope_assessment_invalid' in result['flags']


@pytest.mark.parametrize('damage',['no_mode','no_context_mode','inventory_tamper','wrong_mode'])
def test_missing_or_inconsistent_protocol_does_not_bind_hash(damage):
    src=bound_source();ctx=source_context(src,PIXELS)
    if damage=='no_mode':src['picture_scope_preparation'].pop('source_hash_binding')
    if damage=='no_context_mode':ctx.pop('source_hash_binding')
    if damage=='inventory_tamper':src['picture_scope_candidates'][0]['owned_region_ids']=['invented']
    if damage=='wrong_mode':ctx['source_hash_binding']='unknown'
    assert 'picture_scope_assessment_invalid' in picture_scope_assessment(
        page(blocks=[sentinel(source_image_sha256='bad')]),src,picture_scope_input=ctx)['flags']


@pytest.mark.parametrize('damage',['region','image','page','missing_pixels','duplicate','unknown','nonstring_hash'])
def test_binding_never_repairs_identity_scope_or_pixel_errors(damage):
    src=bound_source();b=sentinel(source_image_sha256='bad');ctx=source_context(src,PIXELS)
    if damage=='region':b['source_region_ids']=['wrong']
    if damage=='image':b['source_image_ref']='other.png'
    if damage=='page':b['pdf_page_number']=2
    if damage=='missing_pixels':ctx['transmitted_picture_refs']=[]
    if damage=='unknown':b=sentinel('unknown',source_image_sha256='bad')
    if damage=='nonstring_hash':b=sentinel(source_image_sha256=123)
    blocks=[b,deepcopy(b)] if damage=='duplicate' else [b]
    result=picture_scope_assessment(page(blocks=blocks),src,picture_scope_input=ctx)
    assert result['flags'] and result['excluded_picture_region_ids']==[]


def test_two_calls_still_have_to_agree_on_picture_eligibility():
    src=bound_source();ctx=source_context(src,PIXELS)
    a=page(blocks=[sentinel('no_text',source_image_sha256='bad1')])
    b=page(blocks=[sentinel('incidental_text',source_image_sha256='bad2')])
    assert picture_scope_consensus_issues([a,b],src,picture_scope_input=ctx)==[]
    b=page(blocks=[sentinel('unknown',source_image_sha256='bad2')])
    assert picture_scope_consensus_issues([a,b],src,picture_scope_input=ctx)
