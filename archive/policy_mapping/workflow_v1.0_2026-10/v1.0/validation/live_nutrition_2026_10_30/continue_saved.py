from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from policy_mapping_workflow import controller
from policy_mapping_workflow.storage import atomic_json,read_json
HERE=Path(__file__).resolve().parent
parent=Path(read_json(HERE/'run-location.json')['directory'])
ancestors=[]
p=parent
while p:
 ancestors.append({'directory':str(p),'requests':len(list((p/'calls').glob('*.json')))})
 previous=(read_json(p/'configuration.json').get('policy_recovery') or {}).get('parent_run')
 p=Path(previous) if previous else None
spent=sum(row['requests'] for row in ancestors)
assert spent<5000
child=controller.create_policy_recovery_run(parent,reuse_completed_analysis=True,
 omission_audit_max_passes=3,max_api_calls=5000-spent)
atomic_json(HERE/'run-location.json',{'directory':str(child)})
atomic_json(HERE/'continuation-logfix.json',{'directory':str(child),'ancestors':ancestors,
 'previous_requests':spent,'remaining_request_limit':5000-spent,
 'reason':'Resume complete third omission round; compact hash-bound audit payloads and streaming history verification'})
print(json.dumps({'directory':str(child),'previous_requests':spent}),flush=True)
