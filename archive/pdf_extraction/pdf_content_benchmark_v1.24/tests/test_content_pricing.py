"""Content-local official table parsing and disjoint cache-write pricing."""
from types import SimpleNamespace
import json

import pytest

from pdf_content_benchmark import catalog
from pdf_content_benchmark.runner import token_totals
from model_extraction_benchmark.catalog import estimate_cost as unchanged_shared_estimate

CARD = '''gpt-6-luna Model
Text tokens
| Metric | Price | Unit |
| --- | ---: | --- |
| Input | $0.1 | 1M tokens |
| Cached input | $0.01 | 1M tokens |
| Cache writes | $0.125 | 1M tokens |
| Output | $0.5 | 1M tokens |
Endpoints
Use the Responses API.
'''
URL = 'https://developers.openai.com/api/docs/models/gpt-6-luna'


def price(source=CARD):
    return catalog.parse_model_document('gpt-6-luna', source, URL, 'now')['pricing']


def call(**overrides):
    return {'usage': {'input_tokens':1000, 'cached_input_tokens':200,
        'cache_write_tokens':300, 'output_tokens':100, **overrides}, 'service_tier_returned':'default'}


def test_current_official_metric_table_and_long_context_threshold():
    source = CARD.replace('Endpoints', '- Prompts with more than 272K input tokens are priced at 2x input and cache rates.\n- Regional processing adds a 10% premium where available.\nEndpoints')
    entry = catalog.parse_model_document('gpt-6-luna', source, URL, 'now')
    pricing = entry['pricing']
    assert pricing['status'] == 'verified'
    assert (pricing['input'], pricing['cached_input'], pricing['cache_write'], pricing['output']) == (.1,.01,.125,.5)
    assert pricing['base_tier_max_input_tokens'] == 272000
    assert pricing['conditional_pricing'] is True
    assert pricing['documentation_sha256'] == entry['documentation_sha256']


@pytest.mark.parametrize('source', [CARD.replace('$0.125','$bad'),
    CARD.replace('1M tokens','1K tokens'), CARD.replace('| Output | $0.5 | 1M tokens |',''),
    CARD.replace('| Input | $0.1 | 1M tokens |','| Input | $0.1 | 1M tokens |\n| Input | $0.2 | 1M tokens |'),
    CARD.replace('Endpoints','Different context rate:\n| Input | $0.2 | 1M tokens |\nEndpoints'),
    CARD.replace('Endpoints',CARD+'\nEndpoints')])
def test_ambiguous_invalid_tables_stay_unavailable(source):
    assert price(source)['status'] != 'verified'


def test_cache_writes_partition_input_and_are_not_additive():
    result = catalog.estimate_cost(price(),[call()],1,0)
    assert result['input_cost'] == pytest.approx(500*.1/1e6)
    assert result['cached_input_cost'] == pytest.approx(200*.01/1e6)
    assert result['cache_write_cost'] == pytest.approx(300*.125/1e6)
    assert result['output_cost'] == pytest.approx(100*.5/1e6)
    assert result['total_estimated_cost'] == pytest.approx(.0001395)
    assert unchanged_shared_estimate(price(),[call()],1,0)['total_estimated_cost'] is None


@pytest.mark.parametrize('usage', [{'cached_input_tokens':800,'cache_write_tokens':300},
    {'cache_write_tokens':-1}, {'cache_write_tokens':1.0}, {'input_tokens':True}, {'output_tokens':-1}])
def test_invalid_usage_partitions_are_refused(usage):
    assert catalog.estimate_cost(price(),[call(**usage)],1,0)['total_estimated_cost'] is None


@pytest.mark.parametrize('mutate', [lambda p,c: p.pop('cache_write'),
    lambda p,c: p.update(conditional_pricing=True),
    lambda p,c: p.update(base_tier_max_input_tokens=999),
    lambda p,c: p.update(input=float('nan')), lambda p,c: p.update(currency='EUR'),
    lambda p,c: c.update(service_tier_returned='fast'), lambda p,c: c.update(usage=None),
    lambda p,c: c.update(regional_processing=True)])
def test_unverified_rates_modes_thresholds_and_missing_usage_refused(mutate):
    p,c=price(),call(); mutate(p,c)
    assert catalog.estimate_cost(p,[c],1,0)['total_estimated_cost'] is None


def test_refresh_reuses_captured_fetches_and_persists_augmented_prices(tmp_path):
    calls=[]
    def fetch(url):
        calls.append(url)
        return CARD
    client=SimpleNamespace(models=SimpleNamespace(list=lambda:[SimpleNamespace(id='gpt-6-luna')]))
    path=tmp_path/'catalog.json'
    result=catalog.refresh_catalog(client,path=path,verify_pricing=True,fetcher=fetch)
    assert len(calls) == 3 and len(set(calls)) == 3
    assert result['models'][0]['pricing']['cache_write'] == .125
    assert catalog.load_catalog(path)['models'][0]['pricing']['cache_write'] == .125
    assert json.loads(path.read_text())['content_pricing_parser_version'] == catalog.PRICING_PARSER_VERSION
    result=catalog.refresh_catalog(client,path=path,fetcher=lambda url:pytest.fail('No documentation fetch'))
    assert result['models'][0]['pricing']['cache_write'] == .125


def test_token_totals_records_cache_write_tokens_and_usage_failures():
    result=token_totals([call(),{'usage':None}])
    assert result['cache_write_tokens'] == 300
    assert result['input_tokens'] == 1000
    assert result['api_calls'] == 2 and result['unreported_usage_calls'] == 1
    assert result['usage_complete'] is False
