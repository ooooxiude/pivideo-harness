import copy
import unittest
from unittest.mock import MagicMock
from .observe import capture, verify


def snapshot(research=False):
    return dict(user_id=1,media_id=9,run_id='id',run=dict(status='RUNNING',reason=None,execution_mode='research' if research else 'lightweight',finished_at=None),receipts=[dict(sequence_no=1,receipt_id='r1',status='SUCCESS',input_hash='a',output_hash='b',duration_ms=10)],task=dict(task_id='id',status='RUNNING',reason=None,agent_run_id='id',finished_at=None) if research else None,report=None)

class ObserveTests(unittest.TestCase):
    def test_crash_pass(self):
        a=snapshot(); b=copy.deepcopy(a); b['run'].update(status='INTERRUPTED',reason='LEASE_EXPIRED',finished_at='time')
        self.assertEqual(verify(a,b,'crash')['status'],'PASS')
    def test_research_crash_worker_failure(self):
        a=snapshot(True); b=copy.deepcopy(a)
        b['run'].update(status='INTERRUPTED',reason='LEASE_EXPIRED',finished_at='time')
        b['task'].update(status='FAILED',reason='WORKER_FAILED',finished_at='time')
        self.assertEqual(verify(a,b,'crash')['status'],'PASS')
    def test_research_crash_lease_expiry(self):
        a=snapshot(True); b=copy.deepcopy(a)
        for row in [b['run'],b['task']]: row.update(status='INTERRUPTED',reason='LEASE_EXPIRED',finished_at='time')
        self.assertEqual(verify(a,b,'crash')['status'],'PASS')
    def test_research_crash_reject_wrong_terminal(self):
        a=snapshot(True); b=copy.deepcopy(a)
        b['run'].update(status='INTERRUPTED',reason='LEASE_EXPIRED',finished_at='time')
        for status, reason, finished in [('RUNNING',None,None),('COMPLETED',None,'time'),('FAILED','TOOL_CALL_BUDGET_EXCEEDED','time'),('CANCELLED','USER_CANCELLED','time'),('FAILED','WORKER_FAILED',None)]:
            with self.subTest(status=status,reason=reason,finished=finished):
                b['task'].update(status=status,reason=reason,finished_at=finished)
                self.assertFalse(verify(a,b,'crash')['checks']['research_terminal'])
    def test_research_crash_other_checks_remain_strict(self):
        a=snapshot(True); b=copy.deepcopy(a)
        b['run'].update(status='INTERRUPTED',reason='LEASE_EXPIRED',finished_at='time')
        b['task'].update(status='FAILED',reason='WORKER_FAILED',finished_at='time')
        b['report']={'stage':'ANALYSIS_COMPLETED'}
        b['receipts'][0]['output_hash']='changed'
        self.assertEqual(verify(a,b,'crash')['status'],'FAIL')
        self.assertFalse(verify(a,b,'crash')['checks']['no_formal_report'])
        self.assertFalse(verify(a,b,'crash')['checks']['prior_receipts_unchanged'])
    def test_cancel_pass(self):
        a=snapshot(True); b=copy.deepcopy(a)
        for row in [b['run'],b['task']]: row.update(status='CANCELLED',reason='USER_CANCELLED',finished_at='time')
        self.assertEqual(verify(a,b,'cancel')['status'],'PASS')
        b['report']={'stage':'ANALYSIS_COMPLETED'}
        self.assertFalse(verify(a,b,'cancel')['checks']['no_formal_report'])
    def test_receipt_change_and_wrong_scope(self):
        a=snapshot(); b=copy.deepcopy(a); b['media_id']=10; b['receipts'][0]['output_hash']='different'
        checks=verify(a,b,'crash')['checks']; self.assertFalse(checks['same_scope']); self.assertFalse(checks['prior_receipts_unchanged'])
    def test_empty_baseline_and_duplicate(self):
        a=snapshot(); a['receipts']=[]; b=copy.deepcopy(a); b['receipts']=[dict(sequence_no=1)]*2
        checks=verify(a,b,'crash')['checks']; self.assertFalse(checks['baseline_has_committed_receipts']); self.assertFalse(checks['unique_contiguous_receipts'])
    def test_capture_read_only(self):
        conn=MagicMock(); cur=conn.cursor.return_value
        cur.fetchone.side_effect=[{'run_id':'id','status':'RUNNING'},None]; cur.fetchall.side_effect=[[],[{'goal_digest':'digest','task_id':'id'}]]
        result=capture(1,9,'id',lambda:conn)
        self.assertIsNone(result['report']); conn.start_transaction.assert_called_once_with(consistent_snapshot=True,isolation_level='REPEATABLE READ',readonly=True)
        self.assertTrue(all(c.args[0].startswith('SELECT') for c in cur.execute.call_args_list)); conn.commit.assert_not_called(); conn.rollback.assert_called_once(); conn.close.assert_called_once()
    def test_missing_run(self):
        conn=MagicMock(); conn.cursor.return_value.fetchone.return_value=None
        with self.assertRaises(ValueError): capture(1,9,'id',lambda:conn)
        conn.close.assert_called_once()
