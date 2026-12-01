import unittest
from unittest.mock import MagicMock
from uuid import uuid4
from datetime import datetime
from fastapi import HTTPException
from app.run_ledger import Scope, Finish, heartbeat_run, finish_run, recover_stale_runs, run_view

class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.scope = Scope(runId=uuid4(), userId=1, mediaId=9, capability='test')
        self.conn = MagicMock()
        self.cur = self.conn.cursor.return_value
        self.cur.rowcount = 1
        self.connect = lambda: self.conn

    def finish(self):
        return Finish(**self.scope.model_dump(), status='SUCCEEDED', reason=None, criticPassed=None,
                      summary=dict(budget={},usage={},cache={},connection={},receipts={},elapsedMs=1,durationLimitMs=1000),receipts=[])

    def test_heartbeat_renews(self):
        self.cur.fetchone.return_value = (1,9,'RUNNING',1)
        heartbeat_run(self.scope,self.connect)
        self.assertEqual(self.cur.execute.call_args.args[1],(90,str(self.scope.runId)))
        self.conn.commit.assert_called_once()

    def test_expired_heartbeat_rejected(self):
        self.cur.fetchone.return_value = (1,9,'RUNNING',0)
        with self.assertRaises(HTTPException) as e: heartbeat_run(self.scope,self.connect)
        self.assertEqual(e.exception.status_code,409)
        self.conn.commit.assert_not_called()

    def test_terminal_heartbeat_rejected(self):
        self.cur.fetchone.return_value = (1,9,'INTERRUPTED',0)
        with self.assertRaises(HTTPException) as e: heartbeat_run(self.scope,self.connect)
        self.assertEqual(e.exception.status_code,409)
        self.conn.rollback.assert_called_once()

    def test_other_owner_rejected(self):
        self.cur.fetchone.return_value = (2,9,'RUNNING',1)
        with self.assertRaises(HTTPException) as e: heartbeat_run(self.scope,self.connect)
        self.assertEqual(e.exception.status_code,404)

    def test_finish_after_expiry_rejected(self):
        self.cur.fetchone.side_effect = [(1,9,'RUNNING',None),(0,)]
        with self.assertRaises(HTTPException) as e: finish_run(self.finish(),self.connect)
        self.assertEqual(e.exception.status_code,409)
        self.assertEqual(self.cur.execute.call_count,2)
        self.conn.commit.assert_not_called()

    def test_late_finish_cannot_overwrite_recovery(self):
        self.cur.fetchone.return_value = (1,9,'INTERRUPTED',None)
        with self.assertRaises(HTTPException) as e: finish_run(self.finish(),self.connect)
        self.assertEqual(e.exception.status_code,409)
        self.assertEqual(self.cur.execute.call_count,1)

    def test_scanner_conditional_bounded_update(self):
        self.cur.rowcount=2
        self.assertEqual(recover_stale_runs(self.connect),2)
        query,args=self.cur.execute.call_args.args
        self.assertIn("WHERE status IN ('RUNNING','STOP_REQUESTED','PENDING','DISPATCHING')",query)
        self.assertIn('lease_expires_at <= UTC_TIMESTAMP(3)',query)
        self.assertIn('LIMIT 100',query)
        self.assertEqual(args,(600,))
        self.conn.commit.assert_called_once()

    def test_scanner_rollback(self):
        self.cur.execute.side_effect=[None,RuntimeError('db error')]
        with self.assertRaises(RuntimeError): recover_stale_runs(self.connect)
        self.conn.rollback.assert_called_once()

    def test_recovered_view_not_claimed_complete(self):
        row=dict(run_id=str(self.scope.runId),media_id=9,execution_mode='lightweight',task_type='VIDEO_RESEARCH',skill='video-research',status='INTERRUPTED',reason='LEASE_EXPIRED',critic_passed=None,started_at=datetime(2026,11,25),finished_at=datetime(2026,11,25,0,2),last_heartbeat_at=datetime(2026,11,25),lease_expires_at=datetime(2026,11,25,0,1,30))
        result=run_view(row)
        self.assertEqual(result['ledgerStatus'],'RECOVERED')
        self.assertEqual(result['leaseExpiresAt'],'2026-11-25T00:01:30.000Z')

if __name__=='__main__': unittest.main()
