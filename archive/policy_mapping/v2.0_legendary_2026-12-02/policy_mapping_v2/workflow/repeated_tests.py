"""Independent sequential or concurrent tests with frozen inputs and a durable index."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import threading
import uuid

from policy_mapping_v2.workflow.storage import atomic_record, digest, read_json, utc_now

_LOCK = threading.Lock()
SIMULTANEOUS_API_LIMIT = 1000


def prepare(template, count, *, reuse_extraction=True, reuse_stage3=False, stop_after=None,
            output_root=None, parallel=False, request_limit=SIMULTANEOUS_API_LIMIT):
    from policy_mapping_v2.workflow import controller
    template = Path(template).resolve()
    manifest = read_json(template/'manifest.json')
    frozen = controller._verify_frozen(template, manifest, check_code=False)
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise ValueError('The number of test runs must be a positive integer')
    if not isinstance(parallel, bool):
        raise ValueError('Parallel testing must be enabled or disabled')
    if (isinstance(request_limit, bool) or not isinstance(request_limit, int)
            or not 1 <= request_limit <= SIMULTANEOUS_API_LIMIT):
        raise ValueError(f'The shared API request limit must be between 1 and {SIMULTANEOUS_API_LIMIT:,}')
    if parallel and not reuse_extraction:
        raise ValueError('Simultaneous tests require the same saved PDF extraction')
    if stop_after and stop_after not in {stage['id'] for stage in controller.STAGES}:
        raise ValueError('Unknown pause stage')
    stage_window = None
    if reuse_extraction and manifest.get('stage_test'):
        from policy_mapping_v2.workflow.stage_ranges import plan_range
        origin = manifest['stage_test']
        stage_window = plan_range(manifest,origin['start'],stop_after or origin['stop'])
        stop_after = stage_window['stop']
    if reuse_extraction:
        previous = controller._previous_outputs(template, manifest)
        documents = previous.get('import', {}).get('documents', [])
        if not documents:
            raise ValueError('Complete PDF extraction and import before repeating policy analysis')
        sources = [doc['content_path'] for doc in documents]
    else:
        documents = manifest['documents']
        sources = [doc['source_pdf_path'] for doc in documents]
    if reuse_stage3 and (not reuse_extraction or manifest['stages']['actions']['status'] not in controller.SUCCESS):
        raise ValueError('Reusing Stage 3 requires completed policy Actions and their saved PDF extraction')
    for source in sources:
        if not Path(source).is_file():
            raise ValueError(f'Test input is unavailable: {source}')
    root = Path(output_root or controller.OUTPUTS).resolve()
    directory = root/'repeated_tests'/uuid.uuid4().hex[:12]
    record = {'version':'independent-policy-tests-v2', 'template':str(template), 'count':count,
        'execution_mode':'parallel' if parallel else 'sequential', 'shared_api_request_limit':request_limit,
        'reuse_extraction':reuse_extraction, 'reuse_stage3':reuse_stage3, 'sources':sources, 'settings':frozen['settings'],
        'country':frozen['country'], 'stop_after':stop_after, 'output_root':str(root),
        'created_at':utc_now(), 'status':'ready', 'runs':[], 'stage_window':stage_window}
    atomic_record(directory/'experiment.md',record)
    return directory


def run(directory, api_keys, *, client_factory=None):
    from policy_mapping_v2.workflow import controller
    directory = Path(directory)
    state = read_json(directory/'experiment.md')
    baseline = None
    state_lock = threading.RLock()
    parallel = state.get('execution_mode', 'sequential') == 'parallel'
    if parallel and not state['reuse_extraction']:
        raise ValueError('Simultaneous tests require the same saved PDF extraction')
    def save():
        with state_lock:
            atomic_record(directory/'experiment.md',state)
    def check_series_stop():
        if (directory/'.stop-requested').exists():
            from policy_mapping_v2.workflow.errors import WorkflowStopped
            raise WorkflowStopped('Test series stopped before another API request.')
    capacity = None
    if parallel:
        from policy_mapping_v2.workflow.network import WireCapacity
        capacity = WireCapacity(request_limit=state.get('shared_api_request_limit', 100), check_cancel=check_series_stop)
    state['status'] = 'running'
    save()

    def execute(record):
        with state_lock:
            if (directory/'.stop-requested').exists():
                record['status'] = 'stopped'
                save()
                return
            record.update(status='running',started_at=utc_now())
            save()
        try:
            kwargs = {'stop_after':state['stop_after'],'client_factory':client_factory}
            if capacity is not None:
                kwargs['api_capacity'] = capacity
            result = controller.execute_run(Path(record['directory']),api_keys,**kwargs)
            with state_lock:
                record.update(status=result['status'],error=result.get('last_error',''))
        except Exception as exc:
            with state_lock:
                record.update(status='failed',error=str(controller.sanitize_for_audit(str(exc))))
        finally:
            with state_lock:
                record['finished_at'] = utc_now()
                save()

    try:
        for index in range(state['count']):
            if (directory/'.stop-requested').exists():
                break
            record = {'number':index + 1,'status':'preparing'}
            state['runs'].append(record)
            atomic_record(directory/'experiment.md',state)
            try:
                kwargs = dict(source_paths=state['sources'] if state['reuse_extraction'] else [],
                    country=state['country'],settings=state['settings'],output_root=Path(state['output_root']),
                    repeat_snapshot=state['template'], repeat_stages=('actions',) if state.get('reuse_stage3') else ())
                if not state['reuse_extraction']:
                    manifest = read_json(Path(state['template'])/'manifest.json')
                    kwargs['pdf_documents'] = [{'filename':doc['filename'], 'pdf_bytes':Path(path).read_bytes()}
                        for doc,path in zip(manifest['documents'],state['sources'],strict=True)]
                if state.get('stage_window'):
                    from policy_mapping_v2.workflow.stage_ranges import prepare as prepare_range
                    child = prepare_range(state['template'],state['stage_window']['start'],
                        state['stage_window']['stop'],settings=state['settings'],
                        output_root=Path(state['output_root']),freeze_conditions=True)
                else:
                    child = controller._create_run(**kwargs)
                config = read_json(child/'configuration.md')
                manifest = read_json(child/'manifest.md')
                identity = digest({**{key:config[key] for key in ('source_hashes','settings','profile_sha256','pricing','code')},
                    'screening':{key:value['source_output_sha256'] for key,value in config.get('repeat_screening',{}).get('stages',{}).items()},
                    'profile_files':{key:value for key,value in manifest['frozen_files'].items() if key.startswith('profile/')},
                    'stage_window':config.get('stage_test',{}).get('checkpoint_hashes')})
                baseline = baseline or identity
                if identity != baseline:
                    raise ValueError('Inputs, rules, model settings, prices or code changed between tests')
                record.update(directory=str(child),status='queued',experiment_identity=identity)
                atomic_record(child/'repeat-test.md',{'experiment':str(directory),'number':index+1,'identity':identity,
                    'execution_mode':state.get('execution_mode','sequential'),
                    'shared_api_request_limit':capacity.request_limit if parallel else None})
                atomic_record(directory/'experiment.md',state)
                if not parallel:
                    execute(record)
            except Exception as exc:
                record.update(status='failed',error=str(controller.sanitize_for_audit(str(exc))))
            atomic_record(directory/'experiment.md',state)
        if parallel:
            pending = [record for record in state['runs'] if record['status'] == 'queued']
            if pending:
                with ThreadPoolExecutor(max_workers=len(pending),thread_name_prefix='policy-repeat') as pool:
                    list(pool.map(execute,pending))
        state['status'] = 'stopped' if (directory/'.stop-requested').exists() else 'finished'
    finally:
        if capacity is not None:
            state['peak_simultaneous_api_requests'] = capacity.peak_requests
        state['finished_at'] = utc_now()
        save()
    return state


def start(directory, api_keys):
    directory = Path(directory)
    with _LOCK:
        if read_json(directory/'experiment.md')['status'] != 'ready':
            raise ValueError('This test series has already started')
        state = read_json(directory/'experiment.md')
        state['status'] = 'starting'
        atomic_record(directory/'experiment.md',state)
    worker = threading.Thread(target=run,args=(directory,dict(api_keys)),daemon=True,name='policy-repeat-tests')
    worker.start()


def stop(directory):
    from policy_mapping_v2.workflow import controller
    directory = Path(directory)
    (directory/'.stop-requested').write_text(utc_now())
    state = read_json(directory/'experiment.md')
    for record in state['runs']:
        if record.get('status') == 'running' and record.get('directory'):
            controller.request_stop(record['directory'])
