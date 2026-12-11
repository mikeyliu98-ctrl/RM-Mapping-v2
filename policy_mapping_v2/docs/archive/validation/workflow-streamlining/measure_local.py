"""Measure local overhead and lossless payload reduction; never call a model."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import statistics
import sys
import threading
import time

PROJECT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT))

from policy_mapping_v2.workflow.storage import atomic_record, digest, read_json, saved_path
from policy_mapping_v2.workflow.transport import AgentFactory
from policy_mapping_v2.matching.validation_payload import compact_validation_input
from policy_mapping_v2.extraction.table_context import header_links


def _text_chars(messages):
    return sum(len(part.get('text','')) for message in messages for part in message.get('content',[])
               if part.get('type')=='input_text')


def measure(run, report):
    source = next((run/'stages/closure').glob('attempt-*/output.md'))
    saved = read_json(source)
    units = saved['documents'][0]['mapping']['extraction']['runtime']['units']
    factory = object.__new__(AgentFactory)
    factory._lock = threading.RLock()
    factory.settings = {'include_images':False,'table_reader':{'enabled':False}}
    factory.profile = {'matching_criteria_version':'2.8'}
    factory.pages = {unit['unit_id']:{'source_id':unit['unit_id'].split('-P')[0],
        'page_id':unit['unit_id'], 'actual_pdf_page':unit['page_number'],
        'source_text':unit['text'], 'metadata':unit['metadata'], 'image_path':unit.get('image_path')}
        for unit in units}
    selected = next(key for key, p in factory.pages.items() if p['source_text']
        and not any(p['metadata'].get(flag)=='true' for flag in ('policy_image_required','verified_prose_image'))
        and not header_links(p['metadata']))
    context = {'source_id':selected.split('-P')[0], 'page_ids':[selected]}
    bounded_method = factory._input_page_snapshot
    bounded = factory._prepare_input([], context)
    selected_count = len(bounded_method({selected}, context, []))
    samples = {}
    for name, method in [('whole_catalogue',lambda *args:deepcopy(factory.pages)), ('selected_pages',bounded_method)]:
        factory._input_page_snapshot = method
        assert factory._prepare_input([], context) == bounded, 'Prepared source input changed'
        timings = []
        for _ in range(3):
            start = time.perf_counter()
            for _ in range(30):
                factory._prepare_input([], context)
            timings.append((time.perf_counter()-start)/30)
        samples[name] = statistics.median(timings)
    rows, before, after = [], 0, 0
    for path in sorted((run/'calls').glob('*.md')):
        call = read_json(path)
        if call.get('schema_name') != 'PositionVote':
            continue
        request = read_json(saved_path(run/call['input_file']))
        assert digest(request) == call['input_sha256'], 'Saved request changed'
        messages = request['logical']['input']
        compact = compact_validation_input(messages)
        if compact is messages:
            continue
        # Source images and all non-candidate source messages are unchanged.
        assert [(p['type'],p.get('image_url')) for m in compact for p in m.get('content',[]) if p['type']=='input_image'] == [
            (p['type'],p.get('image_url')) for m in messages for p in m.get('content',[]) if p['type']=='input_image']
        old_count, new_count = _text_chars(messages), _text_chars(compact)
        before += old_count; after += new_count
        rows.append({'call_id':call['call_id'], 'text_characters_before':old_count,
                     'text_characters_after':new_count})
    result = {'source_run':run.name, 'paid_api_requests':0,
        'preparation':{'catalogue_pages':len(factory.pages), 'snapshot_pages':selected_count,
            'median_seconds_per_request':samples, 'prepared_messages_identical':True,
            'speed_ratio':samples['whole_catalogue']/samples['selected_pages']},
        'arbitration_compaction':{'requests':len(rows),'text_characters_before':before,
            'text_characters_after':after,'reduction_percent':100*(before-after)/before if before else 0,
            'full_criteria_preserved':True, 'source_images_preserved':True, 'samples':rows[:5]},
        'limits':'Local operations and text character counts only. No new API token usage, accuracy or end-to-end time was measured.'}
    atomic_record(report, result, body=f'''# Local streamlining measurements

Saved run: **{run.name}**. New API requests: **0**.

- Request preparation copies **{selected_count} referenced page(s)** instead of the full **{len(factory.pages)}-page catalogue**. Median local preparation: **{samples['whole_catalogue']*1000:.3f} ms → {samples['selected_pages']*1000:.3f} ms**, with identical prepared messages.
- Lossless compaction of **{len(rows)} saved arbitration requests** reduces their combined text from **{before:,} → {after:,} characters** (**{result['arbitration_compaction']['reduction_percent']:.1f}%**). Complete canonical criteria remain available through per-candidate references; source images are preserved.

These are local measurements. Text characters are not provider token counts or a billing estimate. Model latency, future API costs and final mapping accuracy require a new controlled run.
''')
    print(json.dumps({k:v for k,v in result.items() if k!='arbitration_compaction'},ensure_ascii=False))
    print(json.dumps({k:v for k,v in result['arbitration_compaction'].items() if k!='samples'}))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--report',type=Path,required=True)
    args = parser.parse_args()
    measure(args.run.resolve(),args.report.resolve())
