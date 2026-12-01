import unittest
import tempfile
import csv
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock
from types import SimpleNamespace, ModuleType
import sys
from .evaluate import build_report, stats, rate, write_csv, utc_arg, read_database, markdown

T=datetime(2026,11,25,12)

def run(id='a',status='SUCCEEDED',mode='research',review=False,summary=None):
    return dict(run_id=id,media_id=9,execution_mode=mode,task_type='test',skill='test',status=status,reason='USER_CANCELLED' if status=='CANCELLED' else None,critic_passed=review,started_at=T,finished_at=T+timedelta(seconds=5) if status!='RUNNING' else None,summary=summary)

def receipt(id='a',seq=1,status='SUCCESS'):
    return dict(run_id=id,sequence_no=seq,status=status)

def task(id='a',status='CANCELLED',linked='CANCELLED'):
    return dict(task_id=id,status=status,reason='USER_CANCELLED',created_at=T,stop_requested_at=T+timedelta(seconds=2),finished_at=T+timedelta(seconds=5),linked_agent_status=linked)

def summary(tokens=100,expected=1,used=1,requests=1,hits=0,calls=1,reused=0):
    return dict(usage={'totalTokens':tokens},budget={'used':used,'limit':24},cache={'requests':requests,'hits':hits},connection={'calls':calls,'reused':reused},receipts={'total':expected},elapsedMs=4000)

class MetricsTests(unittest.TestCase):
    def test_empty(self):
        report,_,_=build_report([],[],[])
        self.assertIsNone(report['agent_all']['execution_success']['percent'])
        self.assertIsNone(report['research_business']['cancel_latency_ms']['mean'])
        self.assertIn('N/A',markdown(report))

    def test_execution_distinct_from_review(self):
        report,_,_=build_report([run(review=False),run('b',mode='lightweight',review=None)],[],[])
        a=report['agent_all']; self.assertEqual(a['execution_success']['percent'],100)
        self.assertEqual(a['research_review_pass']['percent'],0)
        self.assertEqual(a['research_review_pass']['denominator'],1)
        self.assertIsNone(report['agent_by_mode']['lightweight']['research_review_pass']['percent'])

    def test_missing_not_zero(self):
        report,rows,_=build_report([run(summary=summary(tokens=0)),run('b',summary=None)],[],[])
        m=report['agent_all']['successful_runs_metrics']['total_tokens'];self.assertEqual(m['mean'],0);self.assertEqual(m['n'],1);self.assertEqual(m['eligible'],2)
        self.assertIsNone(rows[1]['total_tokens'])

    def test_cancelled_receipts_and_latency(self):
        report,rows,tasks=build_report([run(status='CANCELLED',review=None,summary=summary(expected=4,used=4))],[receipt(seq=i) for i in range(1,5)],[task()])
        self.assertTrue(rows[0]['receipt_complete']);self.assertEqual(report['agent_all']['persisted_tool_outcomes']['success'],4)
        self.assertEqual(tasks[0]['cancel_latency_ms'],3000);self.assertEqual(report['research_business']['cancelled_with_cancelled_agent'],1)
        self.assertIsNone(report['agent_all']['success_excluding_user_cancellation']['percent'])

    def test_active_not_terminal(self):
        report,_,_=build_report([run(status='RUNNING'),run('b',status='INTERRUPTED')],[],[])
        self.assertEqual(report['agent_all']['execution_success']['denominator'],1)
        self.assertEqual(report['agent_all']['runs'],2)

    def test_receipt_missing_or_duplicate(self):
        _,rows,_=build_report([run(summary=summary(expected=2)),run('b',summary=summary(expected=2)),run('c')],[receipt(),receipt('b'),receipt('b')],[])
        self.assertEqual([r['receipt_complete'] for r in rows],[False,False,None])

    def test_ratio_weighted(self):
        report,_,_=build_report([run(summary=summary(requests=1,hits=1,calls=1,reused=0)),run('b',summary=summary(requests=9,hits=0,calls=9,reused=8))],[],[])
        self.assertEqual(report['agent_all']['cache_hit_rate']['percent'],10)
        self.assertEqual(report['agent_all']['mcp_reuse_rate']['percent'],80)

    def test_percentiles_nearest_rank(self):
        self.assertEqual(stats(list(range(1,21)),20)['p95'],19)
        self.assertEqual(stats([None,4],2)['n'],1)

    def test_utc(self):
        self.assertEqual(utc_arg('2026-11-25T20:00:00+08:00'),T)
        with self.assertRaises(Exception): utc_arg('2026-11-25T20:00:00')

    def test_csv_formula(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'x.csv';write_csv(path,[{'x':'=1+1'}],['x'])
            with path.open(encoding='utf-8-sig') as f: self.assertEqual(next(csv.DictReader(f))['x'],"'=1+1")

    def test_db_readonly_scoped(self):
        conn=MagicMock();cur=conn.cursor.return_value;cur.fetchall.side_effect=[[run()],[],[receipt()]]
        mod=ModuleType('app.database');mod.connect_mysql=lambda:conn
        args=SimpleNamespace(user_id=1,media_id=9,since=T,until=None,run_id=[],limit=10)
        with patch.dict(sys.modules,{'app.database':mod}): read_database(args)
        conn.start_transaction.assert_called_once_with(consistent_snapshot=True,isolation_level='REPEATABLE READ',readonly=True)
        for call in cur.execute.call_args_list: self.assertTrue(call.args[0].startswith('SELECT'))
        self.assertEqual(cur.execute.call_args_list[0].args[1],(1,9,T,11));conn.rollback.assert_called_once();conn.close.assert_called_once()

    def test_db_over_limit_rejected(self):
        conn=MagicMock();conn.cursor.return_value.fetchall.side_effect=[[run(),run('b')],[]]
        mod=ModuleType('app.database');mod.connect_mysql=lambda:conn
        args=SimpleNamespace(user_id=1,media_id=None,since=None,until=None,run_id=[],limit=1)
        with patch.dict(sys.modules,{'app.database':mod}):
            with self.assertRaises(ValueError): read_database(args)
        conn.close.assert_called_once()

if __name__=='__main__': unittest.main()
