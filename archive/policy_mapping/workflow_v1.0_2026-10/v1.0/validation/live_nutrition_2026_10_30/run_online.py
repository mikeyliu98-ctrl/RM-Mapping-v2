"""Execute the user-requested complete online Nutrition workflow, retaining receipts."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import tomllib

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from policy_mapping_workflow import controller
from policy_mapping_workflow.storage import atomic_json, digest, utc_now

PDF = Path('/Users/michaelliu/Documents/Codex/Policy mapping one agent model/Policy Documents Database/Ethiopia/National-Nutrition_Sensitive_Agri_Food_Systems_Strategy_2024.pdf')
HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resume',type=Path)
    args = parser.parse_args()
    secrets_path = ROOT/'.streamlit/secrets.toml'
    configured = tomllib.loads(secrets_path.read_text()) if secrets_path.exists() else {}
    key = os.getenv('OPENAI_API_KEY') or configured.get('OPENAI_API_KEY', '')
    if not key.strip():
        raise ValueError('Configure the OpenAI API key before running')
    if args.resume:
        directory = args.resume.resolve()
    else:
        directory = controller.create_pdf_run([{'filename':PDF.name,'pdf_bytes':PDF.read_bytes()}],
            'Ethiopia', {'max_api_calls':5000,'policy_page_workers':100,
                'pdf_extraction':{'page_workers':100,'audit_workers':100,
                    'preparation':{'preparation_workers':10}}})
    manifest = controller.load_run(directory)
    if [doc['pdf_sha256'] for doc in manifest['documents']] != [digest(PDF.read_bytes())]:
        raise ValueError('Run does not match the selected Nutrition PDF')
    report = {'run_directory':str(directory),'pdf_sha256':digest(PDF.read_bytes()),
        'started_at':utc_now(),'status':'running','authorization':'User explicitly requested running the complete online API pipeline for this PDF and debugging its issues',
        'models_access_verified':['gpt-6-luna','gpt-6-sol']}
    atomic_json(HERE/'run-location.json',{'directory':str(directory)})
    report_path = HERE/('execution-'+str(manifest['run_id'])+'.json')
    atomic_json(report_path,report)
    print(json.dumps({'event':'ONLINE_WORKFLOW_STARTED','directory':str(directory)},ensure_ascii=False),flush=True)
    began = time.perf_counter()
    try:
        controller.record_cost_confirmation(directory)
        state = controller.execute_run(directory,{'openai':key})
        report.update(status=state['status'],api_calls=state.get('api_calls'),cost=state.get('cost'),
            stages={name:stage['status'] for name,stage in state['stages'].items()},
            last_error=state.get('last_error',''),export_output=state['stages']['export'].get('output_path'))
    except BaseException as exc:
        report.update(status='stopped' if isinstance(exc,controller.WorkflowStopped) else 'failed',
            error_type=type(exc).__name__,error=str(exc).replace(key,'[REDACTED]'))
    finally:
        key = ''
        report.update(finished_at=utc_now(),elapsed_seconds=time.perf_counter()-began)
        atomic_json(report_path,report)
    print(json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if report['status'] in {'completed','completed_with_warnings'} else 1


if __name__ == '__main__':
    raise SystemExit(main())
