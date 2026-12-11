"""Read compact live status without printing document payloads or credentials."""
from collections import Counter
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
directory=Path(json.loads((HERE/'run-location.json').read_text())['directory'])
manifest=json.loads((directory/'manifest.json').read_text())
calls=[]
for path in (directory/'calls').glob('*.json'):
    try:
        calls.append(json.loads(path.read_text()))
    except (ValueError,FileNotFoundError):
        pass
report={'directory':str(directory),'status':manifest['status'],
    'stages':{key:value['status'] for key,value in manifest['stages'].items()},
    'calls':dict(Counter(call.get('status') for call in calls)),
    'by_stage':dict(Counter(call.get('stage') for call in calls)),
    'errors':dict(Counter(str(call.get('error'))[:500] for call in calls if call.get('status')=='failed'))}
for stage in ('pdf','actions','targets','evidence','mapping','closure'):
    status=manifest['stages'][stage]
    if status['status']=='running':
        report['active_stage']=stage
        for attempt in status.get('attempts',[])[-1:]:
            path=Path(attempt['directory'])/'artifacts/progress.json'
            if path.exists():
                report['progress']=[{key:row.get(key) for key in ('status','fraction','message')}
                    for row in json.loads(path.read_text()).get('documents',[])]
print(json.dumps(report,indent=2))
