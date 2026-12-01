import io
import json
from unittest.mock import MagicMock
from urllib.error import HTTPError

import pytest
from app.pi_agent import PiAgentClient, PiBudgetError, PiOutputError
from app.research_tasks import ResearchTasks
from app.analysis_status import result_to_markdown, video_time

ID = 'b4f9c751-4d89-4b20-9728-d7c1becbebe3'

@pytest.mark.parametrize('reason', ['TOOL_CALL_BUDGET_EXCEEDED', 'TOKEN_BUDGET_EXCEEDED', 'DEADLINE', 'unknown-private-error'])
def test_gateway_preserves_known_budget_reason(monkeypatch, reason):
    client = PiAgentClient.__new__(PiAgentClient)
    client.token = 'test-token'
    client.base_url = 'http://127.0.0.1:3100/'
    def fail(request, **kwargs):
        raise HTTPError(request.full_url, 504, 'budget', {}, io.BytesIO(json.dumps({
            'errorCode':'ANALYSIS_BUDGET_EXCEEDED','budgetReason':reason}).encode()))
    monkeypatch.setattr('app.pi_agent.open_pi_request', fail)
    with pytest.raises(PiBudgetError) as error:
        client._invoke('agent/analyze', {}, structured=True)
    assert error.value.reason == ('ANALYSIS_BUDGET_EXCEEDED' if reason.startswith('unknown') else reason)


def test_gateway_distinguishes_invalid_json(monkeypatch):
    client = PiAgentClient.__new__(PiAgentClient)
    client.token = 'test-token'; client.base_url = 'http://127.0.0.1:3100/'
    def fail(request, **kwargs):
        raise HTTPError(request.full_url, 422, 'json', {}, io.BytesIO(b'{"errorCode":"INVALID_STRUCTURED_OUTPUT","error":"Executor schema invalid"}'))
    monkeypatch.setattr('app.pi_agent.open_pi_request', fail)
    with pytest.raises(PiOutputError): client._invoke('agent/analyze', {}, structured=True)


def controller(status, attempt=1):
    conn = MagicMock(); cur = conn.cursor.return_value
    cur.rowcount=1
    cur.fetchone.return_value={'status':status,'attempt':attempt,'lease_valid':True}
    return ResearchTasks(lambda:conn), conn, cur


def test_stop_before_first_control_links_only_existing_owned_research_run():
    control, conn, cur = controller('STOP_REQUESTED')
    assert control.agent_control(ID, 3, 9) == 'STOP_REQUESTED'
    sql, params = cur.execute.call_args_list[1].args
    assert 'agent_run_id IS NULL' in sql and 'EXISTS (SELECT 1 FROM agent_runs' in sql
    assert "execution_mode='research'" in sql
    assert params == (ID, ID, ID, 3, 9)
    assert 'STOP_REQUESTED' in cur.execute.call_args_list[2].args[0]
    conn.commit.assert_called_once()


def test_queued_cancel_does_not_invent_link():
    control, conn, cur = controller('CANCELLED', attempt=0)
    assert control.agent_control(ID, 3, 9) == 'STOP_REQUESTED'
    assert not any('SET agent_run_id' in call.args[0] for call in cur.execute.call_args_list)


def test_reason_persisted_and_cancellation_wins():
    control, conn, cur = controller('RUNNING')
    assert control.finish_without_report(ID, 3, 9, 1, failure_reason='TOOL_CALL_BUDGET_EXCEEDED') == 'FAILED'
    assert cur.execute.call_args.args[1] == ('FAILED','TOOL_CALL_BUDGET_EXCEEDED',ID)
    control, conn, cur = controller('STOP_REQUESTED')
    assert control.finish_without_report(ID, 3, 9, 1, failure_reason='TOOL_CALL_BUDGET_EXCEEDED') == 'CANCELLED'
    assert cur.execute.call_args.args[1] == ('CANCELLED','USER_CANCELLED',ID)


@pytest.mark.parametrize('ms, expected',[(0,'00:00'),(60000,'01:00'),(125000,'02:05'),(3723000,'01:02:03')])
def test_timestamp(ms, expected):
    assert video_time(ms) == expected


def test_report_keeps_raw_quotation():
    result={'title':'视频','conclusions':['原文'],'evidence':[{'timestampMs':3723000,'source':'ASR','content':'延迟100ms','claim':'原文'}]}
    report=result_to_markdown(result)
    assert '[01:02:03]' in report and '延迟100ms' in report
    assert result['evidence'][0]['timestampMs']==3723000
