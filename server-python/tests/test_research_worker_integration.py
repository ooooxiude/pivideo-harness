"""No broker, real MySQL or model calls. Exercise the managed orchestration path."""
import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app import research_execution as execution
from app.analysis_submit import AnalysisSubmissionService, AnalysisSubmitError, goal_digest
from app.analysis_status import AnalysisStatusService
from app.analysis_worker import AnalysisProcessor
from app.research_tasks import ResearchConflict, ResearchTasks
from app.video_agent_harness import VideoAgentHarness

ID = 'b4f9c751-4d89-4b20-9728-d7c1becbebe3'
GOAL = '总结'
DIGEST = goal_digest(GOAL, 'GENERAL')
MESSAGE = dict(taskId=ID, userId=3, mediaId=8, action='START_ANALYSIS', userGoal=GOAL, mode='GENERAL')
CONTEXT = {'source':'video','userGoal':'','segments':[{'startMs':0,'endMs':60000,'transcript':'视频证据','ocrTexts':[],'evidenceFrames':[]}]}
PLAN = {'understoodGoal':GOAL,'tasks':['核对证据']}
RESULT = {'title':'总结','conclusions':['视频证据'],'evidence':[{'timestampMs':0,'source':'ASR','content':'视频证据','claim':'视频证据'}], 'suggestions':[], 'sections':[]}
STATE = {'goal':GOAL,'plan':PLAN,'result':RESULT,'critique':{'passed':True},'round':1}


class Control:
    def __init__(self):
        self.row = dict(task_id=ID, status='QUEUED', goal_digest=DIGEST, attempt=0)
        self.cursor = MagicMock()
        self.claims = self.publishes = self.finishes = 0
    def get(self, *identity): return self.row.copy()
    def latest(self, *args): return self.row.copy()
    def claim(self, *args):
        if self.row['status'] != 'QUEUED': return None
        self.claims += 1
        self.row.update(status='RUNNING', attempt=1)
        return 1
    def heartbeat(self, *args): return self.row['status']
    def progress(self, *args):
        if self.row['status'] != 'RUNNING': raise ResearchConflict('progress denied')
    def read_view(self, *args):
        if self.row['status'] == 'COMPLETED': return {**self.row,'report_payload':json.dumps(STATE)}
        return {**self.row,'progress_stage':'AGENT_LOOP'}
    def publish(self, *args):
        if self.row['status'] != 'RUNNING': raise ResearchConflict('stopped')
        args[-1](self.cursor)
        self.publishes += 1
        self.row['status'] = 'COMPLETED'
    def finish_without_report(self, *args, failure_reason="WORKER_FAILED"):
        self.finishes += 1
        self.row['status'] = 'CANCELLED' if self.row['status']=='STOP_REQUESTED' else 'FAILED'
        self.row['reason'] = 'USER_CANCELLED' if self.row['status']=='CANCELLED' else failure_reason
        return self.row['status']


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv('AGENT_RUNTIME','pi')
    control = Control()
    monkeypatch.setattr(execution,'ResearchTasks',lambda:control)
    processor = AnalysisProcessor(MagicMock(), MagicMock(), MagicMock(), publisher_factory=MagicMock(),
        failed_repository=MagicMock(), lease_factory=lambda *a,**kw:nullcontext())
    processor.repository.get_by_id.return_value={'id':8,'user_id':3,'file_path':'video','content_hash':'a'*32}
    processor._context = MagicMock(return_value=CONTEXT)
    processor._event = MagicMock()
    processor._dead_letter = MagicMock()
    processor.checkpoints = MagicMock()
    model = MagicMock(return_value=STATE)
    monkeypatch.setattr(VideoAgentHarness,'run',model)
    return processor,control,model


def test_managed_worker_claim_and_sql_publication(setup):
    processor, control, model = setup
    processor.process(MESSAGE)
    assert control.claims == control.publishes == 1
    assert control.row['status'] == 'COMPLETED'
    assert model.call_args.kwargs['research_task_id'] == ID
    assert control.cursor.execute.call_count == 5
    assert control.cursor.execute.call_args_list[2].args[1][1] == f'goal:{DIGEST}:result'
    assert control.cursor.execute.call_args_list[3].args[1][1] == f'goal:{DIGEST}:stage'
    assert 'UPDATE media_files' in control.cursor.execute.call_args_list[4].args[0]
    processor.repository.update_analysis.assert_not_called()
    processor.checkpoints.save_goal_field.assert_not_called()
    assert processor._event.call_args.args[2] == 'COMPLETED'
    processor.process(MESSAGE)
    assert model.call_count == control.claims == control.publishes == 1


def test_already_running_keeps_message_pending(setup):
    processor, control, model=setup
    control.row.update(status='RUNNING',attempt=1)
    with pytest.raises(ResearchConflict): processor.process(MESSAGE)
    model.assert_not_called()
    assert control.claims == 0


def test_cancelled_queue_is_skipped(setup):
    processor, control, model=setup
    control.row['status']='CANCELLED'
    processor.process(MESSAGE)
    model.assert_not_called()
    assert control.claims == control.publishes == 0


def test_mismatched_digest_never_claims(setup):
    processor, control, model=setup
    processor.process({**MESSAGE,'userGoal':'different'})
    processor._dead_letter.assert_called_once()
    model.assert_not_called()
    assert control.claims == 0


def test_stop_during_model_blocks_report(setup):
    processor, control, model=setup
    def stopping(*a,**kw):
        control.row['status']='STOP_REQUESTED'
        return STATE
    model.side_effect=stopping
    processor.process(MESSAGE)
    assert control.row['status']=='CANCELLED'
    assert control.publishes == 0
    control.cursor.execute.assert_not_called()
    assert processor._event.call_args.args[2]=='CANCELLED'


def test_model_failure_no_automatic_reexecution(setup):
    processor, control, model=setup
    model.side_effect=RuntimeError('mock failure')
    processor.process(MESSAGE)
    assert control.row['status']=='FAILED'
    processor.process(MESSAGE)
    assert model.call_count==1 and control.publishes==0


def test_legacy_message_is_not_acked_in_managed_mode(setup):
    processor, control, model=setup
    with pytest.raises(RuntimeError,match='legacy analysis message'):
        processor.process({k:v for k,v in MESSAGE.items() if k!='taskId'})
    model.assert_not_called()


def test_retired_flag_cannot_disable_unified_worker(setup, monkeypatch):
    processor, control, model=setup
    monkeypatch.setenv('RESEARCH_TASK_CONTROL_ENABLED','false')
    processor.process(MESSAGE)
    assert control.row['status'] == 'COMPLETED'
    model.assert_called_once()


def test_managed_submission_register_before_publish(monkeypatch):
    monkeypatch.setenv('AGENT_RUNTIME','pi')
    control=MagicMock()
    control.register.return_value=ID
    monkeypatch.setattr(execution,'ResearchTasks',lambda:control)
    monkeypatch.setattr('app.analysis_submit.acquire_rate_permit',lambda *a:True)
    published=[]
    def publish(message):
        control.register.assert_called_once_with(message['taskId'],3,8,DIGEST,reuse_report=True)
        published.append(message)
    service=SimpleNamespace(redis=MagicMock(),publisher_factory=lambda:SimpleNamespace(publish=publish))
    assert execution.submit_managed(service,8,GOAL,'GENERAL',3,'media-8')==202
    assert published[0]['userId']==3 and published[0]['action']=='START_ANALYSIS'
    assert published[0]['taskId']


@pytest.mark.parametrize('state,expected', [('FAILED',503),('RUNNING',202),('COMPLETED',202)])
def test_dispatch_ambiguity(monkeypatch,state,expected):
    control=MagicMock()
    control.register.return_value=ID
    control.fail_queued_dispatch.return_value=state
    monkeypatch.setattr(execution,'ResearchTasks',lambda:control)
    monkeypatch.setattr('app.analysis_submit.acquire_rate_permit',lambda *a:True)
    monkeypatch.setenv('AGENT_RUNTIME','pi')
    publisher=MagicMock()
    publisher.publish.side_effect=TimeoutError('mock timeout')
    service=SimpleNamespace(redis=MagicMock(),publisher_factory=lambda:publisher)
    if expected==503:
        with pytest.raises(AnalysisSubmitError) as err: execution.submit_managed(service,8,GOAL,'GENERAL',3,'media-8')
        assert err.value.status_code==503
    else: assert execution.submit_managed(service,8,GOAL,'GENERAL',3,'media-8')==202
    control.fail_queued_dispatch.assert_called_once()


def test_register_reuses_report_under_media_lock():
    conn=MagicMock(); cursor=conn.cursor.return_value
    cursor.fetchone.side_effect=[{'id':8},{'payload':json.dumps(STATE)}]
    assert ResearchTasks(lambda:conn).register(ID,3,8,DIGEST,reuse_report=True) is None
    assert 'FOR UPDATE' in cursor.execute.call_args_list[0].args[0]
    assert cursor.execute.call_count==2
    conn.commit.assert_called_once()


def test_managed_status_uses_sql_not_redis_result(setup):
    processor,control,model=setup
    control.row['status']='RUNNING'
    processor.repository.get_checkpoint_payload.return_value=json.dumps(STATE)
    service=AnalysisStatusService(processor.repository,processor.redis)
    service.checkpoints.load_stage=MagicMock(return_value='AGENT_LOOP')
    assert service.current(8,GOAL,'GENERAL')['state']=='PROCESSING'
    control.row['status']='COMPLETED'
    actual=service.current(8,GOAL,'GENERAL')
    assert actual['state']=='COMPLETED' and actual['taskId']==ID
    assert '视频证据' in actual['result']


def test_managed_harness_does_not_save_official_result():
    checkpoints=MagicMock()
    checkpoints.load_plan.return_value=None
    client=MagicMock()
    client.analyze.return_value={**STATE,'toolCalls':2}
    capability=MagicMock()
    capability.issue.return_value='ticket'
    harness=VideoAgentHarness(checkpoints,lambda:client,lambda:capability)
    harness.run({**CONTEXT,'userGoal':GOAL},8,3,'GENERAL',MagicMock(),research_task_id=ID)
    fields=[call.args[2] for call in checkpoints.save_goal_field.call_args_list]
    assert fields==[]


def test_budget_failure_is_visible_in_sql_status_and_never_publishes(setup):
    from app.pi_agent import PiBudgetError
    processor, control, model = setup
    model.side_effect = PiBudgetError('TOOL_CALL_BUDGET_EXCEEDED')
    processor.process(MESSAGE)
    assert control.row['status'] == 'FAILED' and control.row['reason'] == 'TOOL_CALL_BUDGET_EXCEEDED'
    assert control.publishes == 0
    actual = AnalysisStatusService(processor.repository, processor.redis).current(8, GOAL, 'GENERAL')
    assert actual['state'] == 'FAILED' and '工具调用次数' in actual['message']
    assert '解析失败' not in actual['message']
