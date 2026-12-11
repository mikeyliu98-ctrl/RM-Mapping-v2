"""Opt-in v6 is reproducible without changing frozen v5 experiments."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.prompts import instructions, prompt_version
from pdf_content_benchmark.runner import run_benchmark
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.two_pass import verification_instructions, verification_prompt_version
from pdf_content_benchmark.visual_output_policy import apply_visual_content_policy
from .conftest import FakeClient, page


def test_v5_pilot_prompts_remain_byte_exact():
    directory = Path(__file__).resolve().parents[1]/'outputs/2026-10-20_12-00-24_gpt-6-luna_rules-v2-pilot'
    run = json.loads((directory/'run.json').read_text())
    plan = json.loads((directory/'pilot-plan.json').read_text())
    base = instructions(False, 'text_and_chart_tables', 2)
    assert base == run['prompt']['text']
    assert digest(base.encode()) == run['prompt']['sha256']
    assert verification_instructions(base, 'text_and_chart_tables', 2) == plan['verification_prompt_text']


def test_new_profile_round_trips_and_keeps_legacy_default():
    config = PreparationConfiguration(content_rules_version=3)
    assert PreparationConfiguration.from_snapshot(config.snapshot()) == config
    assert PreparationConfiguration().content_rules_version == 2
    assert PreparationConfiguration.from_snapshot({}).content_rules_version == 1
    assert prompt_version('text_and_chart_tables', 3) == 'faithful-transcription-v6'
    assert verification_prompt_version('text_and_chart_tables', 3) == 'source-page-verification-v6'
    assert instructions(False, 'all_content', 3) == instructions(False, 'all_content', 1)


def test_v6_freezes_same_inputs_and_schema_for_both_models(tmp_path, pdf_bytes, entry):
    clients = []
    def client_factory(*args):
        client = FakeClient(); clients.append(client); return client
    entries = [{**deepcopy(entry), 'case_id': f'C{n:04d}'} for n in [1,2]]
    run = run_benchmark(pdf_bytes=pdf_bytes, filename='source.pdf', entries=entries,
        pdf_configuration=PreparationConfiguration(content_rules_version=3, ocr=False),
        output_root=tmp_path, client_factory=client_factory)
    assert run['prompt']['version'] == 'faithful-transcription-v6'
    assert run['preparation_configuration']['content_rules_version'] == 3
    a, b = clients
    for x,y in zip(a.requests,b.requests,strict=True):
        assert x['instructions']==y['instructions']==run['prompt']['text']
        assert x['input']==y['input'] and x['text']==y['text']
        assert json.loads(x['input'][0]['content'][0]['text'])['content_rules_version'] == 3
    assert all(len(m['calls'])==3 for m in run['models'])


@pytest.mark.parametrize('wording', ['A literal source heading', 'A source paragraph'])
def test_v3_retains_v2_caption_uncertainty_guards(wording):
    value=page(wording)
    value['blocks'][0]['block_type']='caption'
    before=deepcopy(value)
    new,ledger=apply_visual_content_policy(value,policy='text_and_chart_tables',content_rules_version=3)
    assert new['blocks'][0]['text']==wording and new['status']=='partial'
    assert ledger['content_rules_version']==3 and value==before
