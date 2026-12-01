"""Read-only evaluation of PIVideo persisted ledgers (Python 3.10+)."""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from uuid import UUID

TERMINAL = {'SUCCEEDED', 'FAILED', 'CANCELLED', 'INTERRUPTED'}
RESEARCH_TERMINAL = {'COMPLETED', 'FAILED', 'CANCELLED', 'INTERRUPTED'}


def number(v):
    return v if type(v) in (int, float) and math.isfinite(v) and v >= 0 else None


def obj(v):
    if isinstance(v, (str, bytes, bytearray)):
        try:
            v = json.loads(v)
        except (ValueError, UnicodeError):
            return {}
    return v if isinstance(v, dict) else {}


def nested(summary, key, field):
    return number(obj(summary.get(key)).get(field))


def delta_ms(start, end):
    if start is None or end is None:
        return None
    return number((end - start).total_seconds() * 1000)


def rate(n, d):
    return {'numerator': n, 'denominator': d, 'percent': round(n / d * 100, 3) if d else None}


def stats(values, eligible):
    v = sorted(x for x in values if x is not None)
    return {'n': len(v), 'eligible': eligible, 'mean': round(mean(v), 3) if v else None,
            'p50': round(v[math.ceil(.5 * len(v))-1], 3) if v else None,
            'p95': round(v[math.ceil(.95 * len(v))-1], 3) if v else None}


def ratio_pairs(rows, a, b):
    valid = [r for r in rows if r[a] is not None and r[b] is not None and r[a] <= r[b]]
    return {**rate(sum(r[a] for r in valid), sum(r[b] for r in valid)), 'runs_with_metric': len(valid), 'eligible': len(rows)}


def flatten_run(row, receipts):
    s = obj(row.get('summary'))
    counts = Counter(x['status'] for x in receipts)
    expected = nested(s, 'receipts', 'total')
    sequences = [x['sequence_no'] for x in receipts]
    receipt_complete = None if expected is None else (len(receipts) == expected and sorted(sequences) == list(range(1, len(receipts)+1)))
    return dict(run_id=row['run_id'], media_id=row['media_id'], execution_mode=row['execution_mode'],
                task_type=row['task_type'], skill=row['skill'], status=row['status'], reason=row['reason'],
                critic_passed=None if row['critic_passed'] is None else bool(row['critic_passed']),
                started_at=row['started_at'], finished_at=row['finished_at'],
                ledger_elapsed_ms=delta_ms(row['started_at'], row['finished_at']), agent_elapsed_ms=number(s.get('elapsedMs')),
                total_tokens=nested(s, 'usage', 'totalTokens'), input_tokens=nested(s, 'usage', 'inputTokens'), output_tokens=nested(s, 'usage', 'outputTokens'),
                budget_used=nested(s, 'budget', 'used'), budget_limit=nested(s, 'budget', 'limit'),
                cache_requests=nested(s, 'cache', 'requests'), cache_hits=nested(s, 'cache', 'hits'), cache_joins=nested(s, 'cache', 'joins'),
                mcp_calls=nested(s, 'connection', 'calls'), mcp_reused=nested(s, 'connection', 'reused'),
                receipt_count=len(receipts), receipt_expected=expected, receipt_complete=receipt_complete,
                receipt_success=counts['SUCCESS'], receipt_failed=counts['FAILED'], receipt_rejected=counts['REJECTED'],
                receipt_cancelled=counts['CANCELLED'], receipt_incomplete=counts['INCOMPLETE'])


def summarize_runs(rows):
    terminal = [r for r in rows if r['status'] in TERMINAL]
    success = [r for r in terminal if r['status']=='SUCCEEDED']
    research_success = [r for r in success if r['execution_mode']=='research']
    known_review = [r for r in research_success if r['critic_passed'] is not None]
    complete = [r for r in terminal if r['receipt_complete'] is not None]
    return {'runs': len(rows), 'statuses': dict(Counter(r['status'] for r in rows)),
            'failure_reasons': dict(Counter(r['reason'] or 'UNKNOWN' for r in terminal if r['status'] in {'FAILED','INTERRUPTED'})),
            'execution_success': rate(len(success), len(terminal)),
            'success_excluding_user_cancellation': rate(len(success), sum(not (r['status']=='CANCELLED' and r['reason']=='USER_CANCELLED') for r in terminal)),
            'research_review_pass': {**rate(sum(r['critic_passed'] is True for r in known_review), len(known_review)), 'eligible_successful_research_runs': len(research_success)},
            'successful_runs_metrics': {k: stats([r[k] for r in success], len(success)) for k in ('ledger_elapsed_ms','agent_elapsed_ms','total_tokens','budget_used')},
            'terminal_runs_metrics': {k: stats([r[k] for r in terminal], len(terminal)) for k in ('ledger_elapsed_ms','agent_elapsed_ms','total_tokens','budget_used')},
            'cache_hit_rate': ratio_pairs(terminal, 'cache_hits','cache_requests'),
            'mcp_reuse_rate': ratio_pairs(terminal, 'mcp_reused','mcp_calls'),
            'receipt_snapshot_match': {**rate(sum(r['receipt_complete'] for r in complete),len(complete)), 'eligible_terminal_runs': len(terminal)},
            'persisted_tool_outcomes': {k:sum(r['receipt_'+k] for r in terminal) for k in ('success','failed','rejected','cancelled','incomplete')},
            'persisted_tool_success_rate': rate(sum(r['receipt_success'] for r in terminal),sum(r['receipt_success']+r['receipt_failed'] for r in terminal))}


def build_report(runs, receipts, tasks):
    by_run = defaultdict(list)
    for r in receipts:
        by_run[r['run_id']].append(r)
    rows = [flatten_run(r, by_run[r['run_id']]) for r in runs]
    task_rows = []
    for t in tasks:
        item = dict(t)
        item['cancel_latency_ms'] = delta_ms(t['stop_requested_at'],t['finished_at']) if t['status']=='CANCELLED' and t['reason']=='USER_CANCELLED' else None
        item['business_elapsed_ms'] = delta_ms(t['created_at'],t['finished_at'])
        task_rows.append(item)
    terminal = [t for t in task_rows if t['status'] in RESEARCH_TERMINAL]
    cancelled = [t for t in terminal if t['status']=='CANCELLED' and t['reason']=='USER_CANCELLED']
    research = {'tasks':len(task_rows), 'statuses':dict(Counter(t['status'] for t in task_rows)),
                'completion_rate':rate(sum(t['status']=='COMPLETED' for t in terminal),len(terminal)),
                'cancel_latency_ms':stats([t['cancel_latency_ms'] for t in cancelled],len(cancelled)),
                'cancelled_with_linked_agent':sum(t['linked_agent_status'] is not None for t in cancelled),
                'cancelled_with_cancelled_agent':sum(t['linked_agent_status']=='CANCELLED' for t in cancelled)}
    return {'agent_all':summarize_runs(rows), 'agent_by_mode':{m:summarize_runs([r for r in rows if r['execution_mode']==m]) for m in sorted({r['execution_mode'] for r in rows})}, 'research_business':research}, rows, task_rows


def read_database(args):
    # Existing project's .env and connector, no credential duplication.
    from app.database import connect_mysql
    conn = connect_mysql()
    cur = None
    try:
        conn.start_transaction(consistent_snapshot=True, isolation_level='REPEATABLE READ', readonly=True)
        cur = conn.cursor(dictionary=True)
        conditions = ['user_id=%s']; params = [args.user_id]
        if args.media_id is not None:
            conditions.append('media_id=%s'); params.append(args.media_id)
        def cohort(time_col, id_col):
            clauses, values = conditions.copy(), params.copy()
            if args.since:
                clauses.append(f'{time_col}>=%s'); values.append(args.since)
            if args.until:
                clauses.append(f'{time_col}<%s'); values.append(args.until)
            if args.run_id:
                clauses.append(f'{id_col} IN ('+','.join(['%s']*len(args.run_id))+')'); values.extend(args.run_id)
            return ' AND '.join(clauses), values
        where, values = cohort('started_at','run_id')
        cur.execute('SELECT run_id,media_id,execution_mode,task_type,skill,status,reason,critic_passed,started_at,finished_at,summary FROM agent_runs WHERE '+where+' ORDER BY started_at DESC,run_id DESC LIMIT %s', (*values,args.limit+1))
        runs = cur.fetchall()
        where, values = cohort('created_at','task_id')
        # PIVideo research currently uses task_id as run_id. Link is still checked explicitly.
        cur.execute('SELECT t.task_id,t.media_id,t.status,t.reason,t.attempt,t.agent_run_id,t.created_at,t.started_at,t.stop_requested_at,t.finished_at,r.status AS linked_agent_status FROM (SELECT * FROM research_tasks WHERE '+where+' ORDER BY created_at DESC,task_id DESC LIMIT %s) t LEFT JOIN agent_runs r ON t.agent_run_id=r.run_id AND t.user_id=r.user_id AND t.media_id=r.media_id ORDER BY t.created_at DESC,t.task_id DESC', (*values,args.limit+1))
        tasks = cur.fetchall()
        if len(runs)>args.limit or len(tasks)>args.limit:
            raise ValueError('Cohort exceeds --limit; narrow filters or increase limit (no silent truncation).')
        receipts=[]
        for start in range(0,len(runs),200):
            ids=[r['run_id'] for r in runs[start:start+200]]
            cur.execute('SELECT run_id,sequence_no,stage,tool_name,status,duration_ms,charged,reason FROM agent_tool_receipts WHERE run_id IN ('+','.join(['%s']*len(ids))+') ORDER BY run_id,sequence_no',tuple(ids))
            receipts.extend(cur.fetchall())
        return runs, receipts, tasks
    finally:
        if cur is not None: cur.close()
        conn.rollback(); conn.close()


def write_csv(path, rows, columns):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=columns,extrasaction='ignore'); w.writeheader()
        for row in rows:
            # Protect spreadsheet consumers from formula injection; preserve JSON separately.
            w.writerow({k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r','\n')) else v) for k,v in row.items()})


def markdown(report):
    def fmt(x): return 'N/A' if x is None else str(x)
    def frac(r): return f"{r['numerator']}/{r['denominator']} ({fmt(r['percent'])}{'%' if r['percent'] is not None else ''})"
    lines=['# PIVideo Agent Evaluation', '', 'Read-only ledger snapshot. UTC cohort; execution success ≠ evidence review pass.', '', '| Scope | Runs | Execution success | Review pass | Mean tokens (success) | P95 Agent ms (success) | Cache hit | MCP reuse |', '|---|---:|---|---|---:|---:|---|---|']
    for name,s in [('all',report['agent_all']),*report['agent_by_mode'].items()]:
        m=s['successful_runs_metrics']; lines.append(f"| {name} | {s['runs']} | {frac(s['execution_success'])} | {frac(s['research_review_pass'])} | {fmt(m['total_tokens']['mean'])} (n={m['total_tokens']['n']}) | {fmt(m['agent_elapsed_ms']['p95'])} (n={m['agent_elapsed_ms']['n']}) | {frac(s['cache_hit_rate'])} | {frac(s['mcp_reuse_rate'])} |")
    b=report['research_business']; lines += ['', '## Research business', '', f"- Completion: {frac(b['completion_rate'])}",f"- Cancel latency from durable stop request to terminal state (ms): {b['cancel_latency_ms']}",f"- User-cancelled research tasks with linked Agent: {b['cancelled_with_linked_agent']}; linked Agent CANCELLED: {b['cancelled_with_cancelled_agent']}",'','See summary.json for denominators, outcome counts, metric coverage and failure reasons. No causal performance claims from observational runs.']
    return '\n'.join(lines)+'\n'


def utc_arg(value):
    d=datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.tzinfo is None: raise argparse.ArgumentTypeError('Use explicit UTC offset or Z')
    return d.astimezone(timezone.utc).replace(tzinfo=None)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--user-id',type=int,required=True); p.add_argument('--media-id',type=int)
    p.add_argument('--since',type=utc_arg); p.add_argument('--until',type=utc_arg)
    p.add_argument('--run-id',type=lambda s:str(UUID(s)),action='append',default=[])
    p.add_argument('--limit',type=int,default=1000); p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    if a.user_id<=0 or (a.media_id is not None and a.media_id<=0) or not 1<=a.limit<=10000 or (a.since and a.until and a.since>=a.until): p.error('Invalid scope/time/limit')
    if a.out.exists(): p.error('--out must be a new directory (prevents overwriting results)')
    runs, receipts, tasks=read_database(a)
    report, rows, task_rows=build_report(runs,receipts,tasks)
    report['cohort']={'user_id':a.user_id,'media_id':a.media_id,'since_utc':a.since,'until_utc':a.until,'run_ids':a.run_id,'limit':a.limit,'generated_at_utc':datetime.now(timezone.utc)}
    a.out.mkdir(parents=True,exist_ok=False)
    (a.out/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    write_csv(a.out/'runs.csv',rows,list(rows[0]) if rows else ['run_id','status'])
    write_csv(a.out/'research_tasks.csv',task_rows,list(task_rows[0]) if task_rows else ['task_id','status'])
    write_csv(a.out/'tool_receipts.csv',receipts,['run_id','sequence_no','stage','tool_name','status','duration_ms','charged','reason'])
    (a.out/'report.md').write_text(markdown(report),encoding='utf-8')
    print(markdown(report)); print('Output:',a.out.resolve())

if __name__=='__main__': main()
