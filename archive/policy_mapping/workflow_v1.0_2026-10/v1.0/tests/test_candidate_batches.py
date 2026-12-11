from types import SimpleNamespace
import threading
import pytest

from policy_mapping_workflow.candidate_batches import attach,run_batches
from policy_mapping_workflow.scheduling import PageScheduler


@pytest.mark.parametrize('validation',[False,True])
def test_parallel_batches_use_isolated_agents_and_preserve_candidate_order(validation):
    barrier=threading.Barrier(2)
    seen=[]
    class Agent:
        agent_name='adversarial_validation' if validation else 'action_matching'
        def run(self,**values):
            return self.work(values)
        def validate_mappings(self,**values):
            return self.work(values)
        def work(self,values):
            assert len(values['candidates'])==6
            seen.append(id(self))
            barrier.wait(timeout=5)
            return [value['id'] for value in values['candidates']]
    class Logger:
        def log_event(self,**values): pass
    scheduler=PageScheduler(max_workers=2,page_limit=2)
    context={'page_scheduler':scheduler,'logger':Logger(),'check_cancel':lambda:None,'workflow_stage':'mapping'}
    def create(): return attach(Agent(),create,context)
    try:
        agent=create()
        values=[{'id':number,'source_unit_ids':['P1' if number<6 else 'P2']} for number in range(12)]
        method=agent.validate_mappings if validation else agent.run
        assert method(source_id='D001',candidates=values)==list(range(12))
        assert len(set(seen))==2 and id(agent) not in seen
        assert scheduler.peak_pages==2
    finally: scheduler.close()


def test_a_failed_batch_does_not_discard_successful_sibling_work():
    scheduler=PageScheduler(max_workers=2,page_limit=2)
    saved=[]
    def run(batch):
        saved.append(batch[0]['id'])
        if batch[0]['id']==0: raise ValueError('Failed provider/schema result')
        return [batch[0]['id']]
    try:
        with pytest.raises(ValueError,match='Failed provider'):
            run_batches([{'id':0,'source_unit_ids':['P1']},{'id':1,'source_unit_ids':['P2']}],1,
                scheduler,run,lambda:None)
        assert sorted(saved)==[0,1]
    finally: scheduler.close()
