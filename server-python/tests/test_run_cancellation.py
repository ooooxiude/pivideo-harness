import unittest
from unittest.mock import MagicMock
from uuid import uuid4
from fastapi import HTTPException
from app.run_ledger import Scope, Finish, request_stop, finish_run, heartbeat_run, recover_stale_runs

class CancellationTests(unittest.TestCase):
    def setUp(self):
        self.scope=Scope(runId=uuid4(),userId=1,mediaId=9,capability='test')
        self.conn=MagicMock(); self.cur=self.conn.cursor.return_value; self.cur.rowcount=1
        self.connect=lambda:self.conn
    def stop(self):
        return request_stop(1,9,self.scope.runId,self.connect)
    def finish(self):
        return Finish(**self.scope.model_dump(),status='SUCCEEDED',reason=None,criticPassed=None,
            summary=dict(budget={},usage={},cache={},connection={},receipts={},elapsedMs=10,durationLimitMs=1000),receipts=[])
    def test_stop_running(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','RUNNING')
        self.assertEqual(self.stop(),'STOP_REQUESTED');self.conn.commit.assert_called_once()
        self.assertIn('FOR UPDATE',self.cur.execute.call_args_list[0].args[0])
    def test_repeat_stop(self):
        for state in ('STOP_REQUESTED','CANCELLED'):
            self.cur.reset_mock();self.cur.fetchone.return_value=(1,9,'lightweight',state)
            self.assertEqual(self.stop(),state);self.assertEqual(self.cur.execute.call_count,1)
    def test_wrong_owner(self):
        self.cur.fetchone.return_value=(2,9,'lightweight','RUNNING')
        with self.assertRaises(HTTPException) as e:self.stop()
        self.assertEqual(e.exception.status_code,404);self.conn.commit.assert_not_called()
    def test_research_disabled(self):
        self.cur.fetchone.return_value=(1,9,'research','RUNNING')
        with self.assertRaises(HTTPException) as e:self.stop()
        self.assertEqual(e.exception.status_code,409);self.conn.commit.assert_not_called()
    def test_success_wins(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','SUCCEEDED')
        with self.assertRaises(HTTPException) as e:self.stop()
        self.assertEqual(e.exception.status_code,409);self.conn.commit.assert_not_called()
    def test_stop_wins_and_retry(self):
        body=self.finish();self.cur.fetchone.side_effect=[(1,9,'STOP_REQUESTED',None),(1,)]
        self.assertEqual(finish_run(body,self.connect),'CANCELLED')
        args=self.cur.execute.call_args.args[1];self.assertEqual(args[:3],('CANCELLED','USER_CANCELLED',None))
        self.cur.reset_mock();self.cur.fetchone.side_effect=None;self.cur.fetchone.return_value=(1,9,'CANCELLED',args[4])
        self.assertEqual(finish_run(body,self.connect),'CANCELLED');self.assertEqual(self.cur.execute.call_count,1)
    def test_stop_no_renewal(self):
        self.cur.fetchone.return_value=(1,9,'STOP_REQUESTED',1)
        self.assertEqual(heartbeat_run(self.scope,self.connect),'STOP_REQUESTED');self.assertEqual(self.cur.execute.call_count,1)
    def test_expired_stop_rejected(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','RUNNING');self.cur.rowcount=0
        with self.assertRaises(HTTPException) as e:self.stop()
        self.assertEqual(e.exception.status_code,409);self.conn.commit.assert_not_called()
    def test_cancelled_run_expires(self):
        recover_stale_runs(self.connect)
        q=self.cur.execute.call_args.args[0];self.assertIn('STOP_LEASE_EXPIRED',q);self.assertIn("status IN ('RUNNING','STOP_REQUESTED','PENDING','DISPATCHING')",q)
    def test_expired_stop_finish_rejected(self):
        self.cur.fetchone.side_effect=[(1,9,'STOP_REQUESTED',None),(0,)]
        with self.assertRaises(HTTPException) as e:finish_run(self.finish(),self.connect)
        self.assertEqual(e.exception.status_code,409);self.conn.commit.assert_not_called()
