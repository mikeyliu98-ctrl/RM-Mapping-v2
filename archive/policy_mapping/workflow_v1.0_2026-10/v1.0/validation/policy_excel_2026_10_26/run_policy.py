"""Finish the requested rules-based Excel export with real, logged API calls."""
import json
import os
from pathlib import Path
import sys
import time
import tomllib

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from policy_mapping_workflow import controller
from policy_mapping_workflow.storage import atomic_json, utc_now


def main():
    record = json.loads((Path(__file__).parent / 'recovery-run.json').read_text())
    run = Path(record['directory'])
    manifest = controller.load_run(run)
    # execute_run verifies the full freeze under its lease. Avoid hashing the
    # multi-GB preserved recovery twice, or rechecking models used by the parent.
    if manifest['settings']['max_api_calls'] > 100:
        raise ValueError('This recovery must retain the 100-new-request maximum')
    if [d['pdf_sha256'] for d in manifest['documents']] != ['aa074422b49860fd0c4bcaab8b5474e2fe0594c354e321553a2b7b9035905f29']:
        raise ValueError('Unexpected document for the requested policy workbook')
    configured = tomllib.loads((ROOT / '.streamlit/secrets.toml').read_text())
    key = os.environ.get('OPENAI_API_KEY') or configured.get('OPENAI_API_KEY', '')
    if not key:
        raise ValueError('Configure the OpenAI key before running')
    began = time.perf_counter()
    report = {'run_directory': str(run), 'started_at': utc_now(),
        'scope': 'User requested the policy actions/targets Excel workbook under the project rules',
        'max_new_model_requests': 100, 'status': 'starting'}
    report_path = Path(__file__).parent / 'live-policy-run.json'
    atomic_json(report_path, report)
    print(json.dumps(report), flush=True)
    try:
        controller.record_cost_confirmation(run)
        state = controller.execute_run(run, {'openai': key})
        report.update(status=state['status'], stages={k: v['status'] for k, v in state['stages'].items()},
            api_calls=state['api_calls'], cost=state['cost'])
        output = state['stages']['export'].get('output_path')
        if output:
            result = json.loads(Path(output).read_text())
            report.update(artifacts=result['artifacts'], summary=result['summary'], complete_export=result['complete_export'])
    except BaseException as exc:
        report.update(status='stopped' if isinstance(exc, controller.WorkflowStopped) else 'failed',
            error_type=type(exc).__name__, error=str(exc).replace(key, '[REDACTED]'))
    finally:
        key = ''
        report.update(completed_at=utc_now(), elapsed_seconds=round(time.perf_counter()-began, 3))
        atomic_json(report_path, report)
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
