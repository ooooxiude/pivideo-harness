"""Run existing production-module regression tests, grouped by fault family."""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

# Explicit allowlist: no general test discovery or production service startup.
CASES = {
    'FI-01': ('Tool budget', ['tool-budget','tool-gate','tool-receipt'], ['test_research_worker_integration.py::test_budget_failure_is_visible_in_sql_status_and_never_publishes']),
    'FI-02': ('Token / usage budget', ['usage-budget'], ['test_step189d.py::test_gateway_preserves_known_budget_reason']),
    'FI-03': ('Deadline / stalled model', ['runtime'], ['test_step189d.py::test_gateway_preserves_known_budget_reason']),
    'FI-04': ('Skill and capability scope', ['skills-registry','evidence-cache'], ['test_pi_adapters.py::test_capability_matches_independently_generated_java_vector','test_pi_adapters.py::test_capability_rejects_malformed_or_tampered_ticket','test_pi_adapters.py::test_capability_enforces_java_expiry_window']),
    'FI-05': ('MCP failure and cleanup', ['mcp-connection','tool-receipt'], []),
    'FI-06': ('Lease recovery / receipt durability logic', ['run-lifecycle'], ['test_run_lifecycle.py','test_incremental_receipts.py','test_research_tasks_control.py::ControlTests::test_recover']),
    'FI-07': ('Duplicate delivery and claim', [], ['test_quick_run_binding.py','test_research_worker_integration.py::test_managed_worker_claim_and_sql_publication','test_research_worker_integration.py::test_already_running_keeps_message_pending','test_research_tasks_control.py::ControlTests::test_duplicate_claim']),
    'FI-08': ('User cancellation', ['research-control','run-lifecycle'], ['test_run_cancellation.py','test_quick_run_binding.py','test_research_cancel_integration.py','test_step189d.py::test_stop_before_first_control_links_only_existing_owned_research_run']),
    'FI-09': ('Late report and stale attempt', ['tool-receipt'], ['test_research_tasks_control.py::ControlTests::test_publish_after_stop','test_research_tasks_control.py::ControlTests::test_publish_stale_attempt','test_research_tasks_control.py::ControlTests::test_publish_expired_during_write','test_research_worker_integration.py::test_stop_during_model_blocks_report','test_research_cancel_integration.py::ResearchCancelTests::test_cancelled_view_never_loads_report']),
    'FI-10': ('Cache hit / singleflight / scope', ['evidence-cache','tool-receipt'], []),
}


def execute(command, cwd, log, timeout):
    env = dict(os.environ, ANALYSIS_WORKER_ENABLED='false', PYTHONIOENCODING='utf-8')
    start = time.monotonic()
    try:
        proc = subprocess.run(command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, check=False)
        output = proc.stdout or b''
        status = 'PASS' if proc.returncode == 0 else 'FAIL'
        code = proc.returncode
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or b'') + b'\nRunner timeout\n'; status='TIMEOUT'; code=None
    except OSError as exc:
        output = str(exc).encode('utf-8'); status='ERROR'; code=None
    log.write_bytes(output)
    return dict(status=status, exit_code=code, elapsed_seconds=round(time.monotonic()-start,3), log=log.name, command=command)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--case',choices=CASES,action='append')
    p.add_argument('--timeout',type=int,default=120)
    p.add_argument('--python-root',type=Path,default=Path(__file__).resolve().parents[2])
    p.add_argument('--node-root',type=Path)
    p.add_argument('--node-js-dir',type=Path,help='Explicit alternative: already transpiled test tree (no type check).')
    a=p.parse_args(argv)
    if a.timeout<1: p.error('--timeout must be positive')
    py=a.python_root.resolve(); node=(a.node_root or py.parent/'pi-agent').resolve(); out=a.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    results=[]
    for key in dict.fromkeys(a.case or CASES):
        title, nts, pts=CASES[key]; checks=[]
        if nts:
            if a.node_js_dir:
                cwd=a.node_js_dir.resolve(); paths=[str(cwd/(n+'.test.js')) for n in nts]; cmd=['node','--test',*paths]
            else:
                cwd=node; paths=[str(node/'src'/(n+'.test.ts')) for n in nts]; cmd=['node','--import','tsx','--test',*paths]
            checks.append(execute(cmd,cwd,out/f'{key}-node.log',a.timeout))
        if pts:
            checks.append(execute([sys.executable,'-m','pytest','-q',*[f'tests/{t}' for t in pts]],py,out/f'{key}-python.log',a.timeout))
        status='PASS' if checks and all(c['status']=='PASS' for c in checks) else 'FAIL'
        results.append(dict(case=key,title=title,status=status,level='SIMULATED',checks=checks))
        print(f'{key} {status}: {title}',flush=True)
    (out/'summary.json').write_text(json.dumps({'level':'SIMULATED','cases':results},indent=2),encoding='utf-8')
    lines=['# Fault injection regression','', 'Simulation / mocked dependencies; not a real MySQL, broker or process-crash experiment.','', '| Case | Status | Scope |','|---|---|---|']
    lines += [f"| {r['case']} | {r['status']} | {r['title']} |" for r in results]
    (out/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('Output:',out)
    return 0 if all(r['status']=='PASS' for r in results) else 1

if __name__=='__main__': raise SystemExit(main())
