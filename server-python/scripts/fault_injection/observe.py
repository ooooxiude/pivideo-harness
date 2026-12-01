"""Read-only before/after verification of a deliberately isolated live run."""
import argparse
import json
from pathlib import Path
from uuid import UUID


def capture(user_id, media_id, run_id, connect=None):
    if connect is None:
        from app.database import connect_mysql
        connect=connect_mysql
    conn=connect(); cur=None
    try:
        conn.start_transaction(consistent_snapshot=True,isolation_level='REPEATABLE READ',readonly=True)
        cur=conn.cursor(dictionary=True)
        cur.execute('SELECT run_id, execution_mode, status, reason, finished_at FROM agent_runs WHERE user_id=%s AND media_id=%s AND run_id=%s',(user_id,media_id,run_id))
        run=cur.fetchone()
        if not run: raise ValueError('No matching Agent Run in selected scope')
        cur.execute('SELECT sequence_no, receipt_id, stage, tool_name, status, source, input_hash, output_hash, started_at, duration_ms, budget_used, charged, evidence_count, reason FROM agent_tool_receipts WHERE run_id=%s ORDER BY sequence_no',(run_id,))
        receipts=cur.fetchall()
        cur.execute('SELECT task_id, status, reason, attempt, agent_run_id, goal_digest, finished_at FROM research_tasks WHERE user_id=%s AND media_id=%s AND (task_id=%s OR agent_run_id=%s)',(user_id,media_id,run_id,run_id))
        tasks=cur.fetchall()
        if len(tasks)>1: raise ValueError('Ambiguous research task link')
        task=tasks[0] if tasks else None
        report=None
        if task:
            cur.execute('SELECT stage, SHA2(payload,256) AS payload_hash, updated_at FROM agent_checkpoints WHERE media_id=%s AND checkpoint_key=%s',(media_id,f"goal:{task['goal_digest']}:result"))
            report=cur.fetchone()
        return json.loads(json.dumps(dict(user_id=user_id,media_id=media_id,run_id=run_id,run=run,receipts=receipts,task=task,report=report),default=str))
    finally:
        if cur is not None: cur.close()
        conn.rollback(); conn.close()


def verify(before, after, scenario):
    checks={}
    checks['same_scope']=all(before.get(k)==after.get(k) for k in ('user_id','media_id','run_id'))
    checks['baseline_running']=before['run']['status']=='RUNNING'
    checks['baseline_has_committed_receipts']=bool(before['receipts'])
    # Exact row preservation, not merely count preservation.
    previous={r['sequence_no']:r for r in before['receipts']}; current={r['sequence_no']:r for r in after['receipts']}
    checks['prior_receipts_unchanged']=all(current.get(k)==v for k,v in previous.items())
    checks['unique_contiguous_receipts']=len(current)==len(after['receipts']) and sorted(current)==list(range(1,len(current)+1))
    expected=('INTERRUPTED','LEASE_EXPIRED') if scenario=='crash' else ('CANCELLED','USER_CANCELLED')
    checks['agent_terminal']=(after['run']['status'],after['run']['reason'])==expected and bool(after['run']['finished_at'])
    if before['run']['execution_mode']=='research':
        # Fresh goal required, so an existing report cannot mask a late publication.
        checks['fresh_goal_no_report']=before.get('task') is not None and before.get('report') is None
        checks['no_formal_report']=after.get('report') is None
        checks['same_research_task']=bool(before.get('task') and after.get('task') and before['task']['task_id']==after['task']['task_id'])
        # The worker can fail the business task on transport loss before the
        # Agent lease expires; alternatively the research lease can expire.
        research_expected = {('FAILED', 'WORKER_FAILED'), ('INTERRUPTED', 'LEASE_EXPIRED')} if scenario == 'crash' else {('CANCELLED', 'USER_CANCELLED')}
        checks['research_terminal']=bool(after.get('task') and (after['task']['status'],after['task']['reason']) in research_expected and after['task']['finished_at'])
        checks['research_link']=bool(after.get('task') and after['task']['agent_run_id']==after['run_id'])
    return {'scenario':scenario,'level':'LIVE_LEDGER_OBSERVATION','status':'PASS' if all(checks.values()) else 'FAIL','checks':checks,'before_receipts':len(before['receipts']),'after_receipts':len(after['receipts'])}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--user-id',type=int,required=True); p.add_argument('--media-id',type=int,required=True)
    p.add_argument('--run-id',type=lambda s:str(UUID(s)),required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--before',type=Path); p.add_argument('--scenario',choices=['crash','cancel'])
    a=p.parse_args(argv)
    if min(a.user_id,a.media_id)<1: p.error('IDs must be positive')
    if bool(a.before)!=bool(a.scenario): p.error('--before and --scenario must be supplied together')
    if a.before and a.before.resolve()==a.out.resolve(): p.error('output must not overwrite the before snapshot')
    result=capture(a.user_id,a.media_id,a.run_id)
    if a.before:
        result={'snapshot':result,'verification':verify(json.loads(a.before.read_text(encoding='utf-8')),result,a.scenario)}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result['verification'] if 'verification' in result else {'status':result['run']['status']},indent=2))
    return int(result.get('verification',{}).get('status')=='FAIL')

if __name__=='__main__': raise SystemExit(main())
