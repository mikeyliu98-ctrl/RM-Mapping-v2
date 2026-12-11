"""Independent stage-range tests with frozen, zero-charge upstream checkpoints."""
from copy import deepcopy
from pathlib import Path
import json
import os
import shutil

from policy_mapping_v2.workflow.storage import (
    atomic_record,
    digest,
    file_digest,
    read_json,
    record_blob_files,
    saved_path,
    utc_now,
)


def plan_range(manifest, start, stop):
    from policy_mapping_v2.workflow.controller import STAGES, SUCCESS
    ordered = [s['id'] for s in STAGES]
    if start not in ordered or stop not in ordered or ordered.index(start) > ordered.index(stop):
        raise ValueError('Choose an end stage at or after the start stage')
    selected = ordered[ordered.index(start):ordered.index(stop)+1]
    requirements = {s['id']:s['requires'] for s in STAGES}
    needed = set()
    def visit(stage):
        for parent in requirements[stage]:
            if parent not in selected and parent not in needed:
                needed.add(parent)
                visit(parent)
    for stage in selected:
        visit(stage)
    reused = [s for s in ordered if s in needed]
    unavailable = [s for s in reused if manifest['stages'].get(s,{}).get('status') not in SUCCESS]
    if unavailable:
        raise ValueError('Complete these saved prerequisites first: '+', '.join(unavailable))
    return {'start':start, 'stop':stop, 'selected_stages':selected, 'reused_stages':reused}


class Assets:
    """Copy only referenced assets; source receipts never enter the new API cache."""
    def __init__(self, parent, child):
        self.parent, self.child = Path(parent), Path(child)
        self.known = {}

    def copy(self, source, target=None):
        source = Path(source).resolve()
        if source in self.known and (target is None or Path(self.known[source]) == target):
            return self.known[source]
        expected = file_digest(source)
        target = target or self.child/'inputs/stage-test-assets'/(expected+source.suffix)
        target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():
            try:
                os.link(source,target)
            except OSError:
                shutil.copyfile(source,target)
        if file_digest(target) != expected:
            raise ValueError('Source asset changed while preparing the test')
        self.known[source] = str(target.resolve())
        return self.known[source]

    def receipt(self, source):
        source = Path(source).resolve()
        if source in self.known:
            return self.known[source]
        call = read_json(source)
        root = source.parent.parent
        request = (root/call['input_file']).resolve()
        if root not in request.parents or digest(read_json(request)) != call['input_sha256']:
            raise ValueError('Saved visual receipt has changed input or an unsafe request path')
        target = self.child/'inputs/stage-test-proof-history'/digest(str(root))[:16]
        self.copy(request,target/call['input_file'])
        result = self.copy(source,target/'calls'/source.name)
        for record in (request, source):
            for blob in record_blob_files(record):
                self.copy(blob, target/'blobs'/blob.name)
        return result

    def freeze(self, value, key=''):
        if isinstance(value,dict):
            if value.get('image_path'):
                metadata = value.get('metadata') or {}
                expected = metadata.get('table_image_sha256') or metadata.get('policy_image_sha256')
                if expected and file_digest(value['image_path']) != expected:
                    raise ValueError('Reused source image differs from its verified evidence')
            if key == 'artifact_hashes':
                result = {}
                for relative, expected in value.items():
                    source = (self.parent/relative).resolve()
                    if self.parent not in source.parents or file_digest(source) != expected:
                        raise ValueError('Reused stage artifact changed or escaped the workflow')
                    target = self.child/relative
                    self.copy(source,target)
                    result[str(target.relative_to(self.child))] = expected
                return result
            return {k:self.freeze(v,k) for k,v in value.items()}
        if isinstance(value,list):
            return [self.freeze(v,key) for v in value]
        if isinstance(value,str):
            if key == 'visual_evidence_proofs':
                return json.dumps(self.freeze(json.loads(value)),ensure_ascii=False)
            if key == 'call_file' and value:
                return self.receipt(value)
            if key in {'source_path','authoritative_pdf_path','source_pdf_path','content_path',
                       'image_path','assembled_path','source_paths'} and value:
                return self.copy(value)
        return value


def prepare(parent, start, stop, *, settings=None, output_root=None, freeze_conditions=False):
    """Prepare locally only. Selected stages have no inherited response cache."""
    from policy_mapping_v2.workflow import controller
    from policy_mapping_v2.workflow.logbook import DurableAuditLogger
    from policy_mapping_v2.workflow.policy_resume import seed_policy_checkpoints
    parent = Path(parent).resolve()
    lease = controller._lease(parent)
    child = None
    try:
        manifest = read_json(controller._manifest_path(parent))
        frozen = controller._verify_frozen(parent,manifest,check_code=False)
        plan = plan_range(manifest,start,stop)
        chosen = controller.normalize_settings(settings or frozen['settings'])
        if freeze_conditions and chosen != frozen['settings']:
            raise ValueError('Independent repetitions must preserve the frozen model settings')
        if chosen['pdf_extraction'] != frozen['settings']['pdf_extraction'] and start != 'pdf':
            raise ValueError('PDF extraction settings cannot change while reusing saved extraction')
        # Load/verify only required checkpoints; unrelated later failures do not
        # prevent an earlier isolated test.
        subset = deepcopy(manifest)
        for key,state in subset['stages'].items():
            if key not in plan['reused_stages']:
                state['status'] = 'pending'
        previous = controller._previous_outputs(parent,subset)
        if start == 'pdf':
            docs = manifest['documents']
            uploads = []
            for doc in docs:
                source = Path(doc['source_pdf_path'])
                if file_digest(source) != doc['pdf_sha256']:
                    raise ValueError('The saved original PDF changed')
                uploads.append({'filename':doc['filename'],'pdf_bytes':source.read_bytes()})
            child = controller.create_pdf_run(uploads,frozen['country'],settings=chosen,output_root=output_root)
        else:
            imported = previous.get('import') or {}
            paths = [doc['content_path'] for doc in imported.get('documents',[])]
            if not paths:
                pdf = previous.get('pdf') or {}
                paths = pdf.get('source_paths') or [d.get('assembled_path') or d.get('content_path')
                    for d in pdf.get('documents',[]) if d.get('assembled_path') or d.get('content_path')]
            if not paths:
                raise ValueError('The saved extraction has no assembled content to reuse')
            child = controller._create_run(paths,frozen['country'],settings=chosen,output_root=output_root,
                repeat_snapshot=parent if freeze_conditions else None)
        state = read_json(child/'manifest.md')
        config = read_json(child/'configuration.md')
        assets = Assets(parent,child)
        seeds = {}
        imported = read_json(state['stages']['import']['output_path']) if start != 'pdf' else {}
        docs = {d['source_id']:d for d in imported.get('documents',[])}
        for stage in plan['reused_stages']:
            if stage in {'pdf','import'}:
                continue  # create_run already froze the same extraction locally.
            output = deepcopy(previous[stage])
            if {d['source_id'] for d in output['documents']} != set(docs):
                raise ValueError('Reused checkpoint document inventory differs')
            for row in output['documents']:
                extraction = row.get('extraction') or row.get('mapping',{}).get('extraction') or row
                runtime = extraction.get('runtime',{})
                doc = docs[row['source_id']]
                record = runtime.get('record',{})
                if (record.get('authoritative_pdf_sha256') != doc['pdf_sha256'] or
                    record.get('normalized_text_sha256') != digest('\n\f\n'.join(u['text'] for u in doc['units']).encode())):
                    raise ValueError('Reused policy checkpoint belongs to different PDF content')
            output = assets.freeze(output)
            path = atomic_record(child/'inputs/stage-test-checkpoints'/f'{stage}.md',output)
            original = manifest['stages'][stage]
            seeds[stage] = {'checkpoint':str(path),'sha256':file_digest(path),'status':original['status'],
                'source_run':str(parent),'source_output':original['output_path'],
                'source_output_sha256':original['output_sha256'],'new_api_calls':0}
        logger = DurableAuditLogger.open(child,run_id=state['run_id'],started_at_utc=state['created_at'])
        seed_policy_checkpoints(child,state,{'stages':seeds},logger)
        if start == 'import':
            # The selected Python import stage may be rerun without any OCR.
            state['stages']['import'].update(status='pending',output_path=None,output_sha256=None)
        origin = {**plan,'parent_run':str(parent),'parent_configuration_sha256':manifest['configuration_sha256'],
            'parent_profile_sha256':frozen['profile_sha256'],'parent_models':frozen['settings']['agents'],
            'checkpoint_hashes':{s:manifest['stages'][s].get('output_sha256') for s in plan['reused_stages']},
            'independent_selected_stage_responses':True,'created_at':utc_now()}
        config['stage_test'] = origin
        state['stage_test'] = origin
        atomic_record(child/'configuration.md',config)
        state['configuration_sha256'] = digest(config)
        state['frozen_files'] = {str(p.relative_to(child)):file_digest(p) for folder in ('inputs','profile')
            for p in (child/folder).rglob('*') if p.is_file()}
        state['frozen_files']['configuration.md'] = file_digest(child/'configuration.md')
        logger.log_event(pipeline_stage='workflow',event_type='STAGE_RANGE_TEST_PREPARED',status='RECORDED',
            summary='Prepared an independent stage-range test using verified upstream outputs.',payload=origin)
        logger.checkpoint(journal_only=chosen['lean_artifacts'])
        controller._save(child,state)
        return child
    except BaseException:
        # Preparation never starts a job. Remove only this function's incomplete
        # child so it cannot appear as a ready, unbound workflow in the picker.
        if child is not None and child.resolve() != parent:
            shutil.rmtree(child,ignore_errors=True)
        raise
    finally:
        lease.close()
