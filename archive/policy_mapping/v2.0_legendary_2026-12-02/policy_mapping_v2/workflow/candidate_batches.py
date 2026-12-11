"""Parallel independent candidate batches without changing production agents."""
from dataclasses import dataclass


@dataclass(frozen=True)
class CandidateBatch:
    candidates: list
    primary_unit_ids: list
    context_unit_ids: list


def run_batches(candidates, size, scheduler, runner, check_cancel):
    futures=[]
    for start in range(0,len(candidates),size):
        check_cancel()
        batch=candidates[start:start+size]
        pages=sorted({page for candidate in batch for page in
            (candidate.get('source_unit_ids',[]) if isinstance(candidate,dict) else candidate.source_unit_ids)})
        # Unknown page provenance cannot disappear from resource accounting.
        work=CandidateBatch(batch,pages or ['candidate-batch-with-unavailable-page'],[])
        futures.append(scheduler.submit(work,lambda work:runner(work.candidates)))
    result,failures=[],[]
    for future in futures:
        try:
            result.extend(future.result())
        except BaseException as exc:
            failures.append(exc)
    if failures:
        raise failures[0]
    return result


def attach(agent, create_agent, context):
    scheduler=context.get('page_scheduler')
    if scheduler is None:
        return agent
    from policy_mapping_v2.core.config import MATCH_BATCH_SIZE, VALIDATION_BATCH_SIZE
    name=getattr(agent,'agent_name','')
    method='run' if name in {'action_matching','target_matching'} else 'validate_mappings' if hasattr(agent,'validate_mappings') else None
    if method is None:
        return agent
    original=getattr(agent,method)
    size=getattr(agent,'workflow_batch_size',MATCH_BATCH_SIZE) if method=='run' else VALIDATION_BATCH_SIZE
    def parallel(**values):
        candidates=values['candidates']
        if len(candidates)<=size:
            return original(**values)
        context['logger'].log_event(pipeline_stage=context.get('workflow_stage','mapping'),
            event_type='PARALLEL_CANDIDATE_BATCHES',status='RUNNING',source_id=values['source_id'],
            summary='Independent candidate batches share the bounded page scheduler.',
            payload={'agent':name,'method':method,'candidates':len(candidates),'batch_size':size,
                'batch_count':(len(candidates)+size-1)//size,'page_limit':scheduler.limit})
        def one(batch):
            isolated=create_agent()
            if hasattr(agent, 'workflow_roadmap_inputs'):
                isolated.workflow_roadmap_inputs = agent.workflow_roadmap_inputs
            return getattr(isolated,method)(**{**values,'candidates':batch})
        return run_batches(candidates,size,scheduler,one,context['check_cancel'])
    setattr(agent,method,parallel)
    return agent
