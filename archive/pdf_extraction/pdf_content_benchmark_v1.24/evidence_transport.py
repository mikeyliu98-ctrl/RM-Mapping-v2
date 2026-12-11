"""Bind successful local evidence records to their archived raw API response."""
from types import SimpleNamespace
from .adapters import usage_snapshot


def validate_successful_transport(call,*,model,stage,page_ids):
    raw=call.get('response') or {}
    output=[]
    for item in raw.get('output',[]):
        if item.get('type')=='message':
            output.extend(c['text'] for c in item.get('content',[]) if c.get('type')=='output_text')
    # Offline transport fixtures expose the same property directly.
    text=''.join(output) if output else raw.get('output_text')
    if (call.get('status')!='succeeded' or call.get('schema_valid') is not True
        or call.get('model_id_requested')!=model or call.get('stage')!=stage or call.get('page_ids')!=page_ids
        or not call.get('response_id') or call['response_id']!=raw.get('id')
        or call.get('model_id_returned')!=raw.get('model') or raw.get('status')!='completed'
        or text!=call.get('output_text')
        or usage_snapshot(SimpleNamespace(usage=raw.get('usage')))!=call.get('usage')):
        raise ValueError('Successful evidence differs from its raw response, model, usage or source task')
    return True
