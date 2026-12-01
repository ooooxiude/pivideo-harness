import unittest
from unittest.mock import MagicMock
from uuid import uuid4
from fastapi import HTTPException
from app.run_ledger import Start, prepare_quick_run, claim_quick_run, start_run, request_stop, recover_stale_runs

class QuickRunBindingTests(unittest.TestCase):
    def setUp(self):
        self.id=uuid4(); self.conn=MagicMock(); self.cur=self.conn.cursor.return_value; self.cur.rowcount=1
        self.connect=lambda:self.conn
        self.start=Start(runId=self.id,userId=1,mediaId=9,capability='test',executionMode='lightweight',taskType='RESEARCH_MEMORY',skill='research-memory',prepared=True)
    def prepare(self): return prepare_quick_run(1,9,self.id,self.connect)
    def claim(self): return claim_quick_run(1,9,self.id,self.connect)
    def stop(self): return request_stop(1,9,self.id,self.connect)
    def test_prepare(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','PENDING'); self.assertEqual(self.prepare(),'PENDING')
        self.assertEqual(self.cur.execute.call_args_list[0].args[1][:3],(str(self.id),1,9))
    def test_prepare_not_revive(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','CANCELLED'); self.assertEqual(self.prepare(),'CANCELLED')
    def test_prepare_wrong_owner(self):
        self.cur.fetchone.return_value=(2,9,'lightweight','PENDING')
        with self.assertRaises(HTTPException) as e:self.prepare()
        self.assertEqual(e.exception.status_code,404)
    def test_claim_once(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','PENDING');self.claim()
        self.assertIn("status='DISPATCHING'",self.cur.execute.call_args.args[0])
    def test_duplicate_claim(self):
        for state in ('DISPATCHING','RUNNING','CANCELLED','SUCCEEDED','STOP_REQUESTED','INTERRUPTED'):
            self.cur.fetchone.return_value=(1,9,'lightweight',state)
            with self.assertRaises(HTTPException):self.claim()
        self.conn.commit.assert_not_called()
    def test_claim_other_video(self):
        self.cur.fetchone.return_value=(1,10,'lightweight','PENDING')
        with self.assertRaises(HTTPException) as e:self.claim()
        self.assertEqual(e.exception.status_code,404)
    def test_expired_claim(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','PENDING');self.cur.rowcount=0
        with self.assertRaises(HTTPException):self.claim()
    def test_cancel_before_start(self):
        for state in ('PENDING','DISPATCHING'):
            self.cur.fetchone.return_value=(1,9,'lightweight',state);self.assertEqual(self.stop(),'CANCELLED')
    def test_cancelled_start_never_revives(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','PENDING','pending','CANCELLED')
        self.assertEqual(start_run(self.start,self.connect),'CANCELLED');self.assertEqual(self.cur.execute.call_count,1)
    def test_start_updates_skill(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','PENDING','pending','DISPATCHING')
        self.assertEqual(start_run(self.start,self.connect),'RUNNING');self.assertEqual(self.cur.execute.call_args.args[1][:2],('RESEARCH_MEMORY','research-memory'))
    def test_start_retry_stop_requested(self):
        self.cur.fetchone.side_effect=[(1,9,'lightweight','RESEARCH_MEMORY','research-memory','STOP_REQUESTED'),(1,)]
        self.assertEqual(start_run(self.start,self.connect),'STOP_REQUESTED')
    def test_start_unclaimed(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','PENDING','pending','PENDING')
        with self.assertRaises(HTTPException):start_run(self.start,self.connect)
    def test_start_other_owner(self):
        self.cur.fetchone.return_value=(2,9,'lightweight','PENDING','pending','DISPATCHING')
        with self.assertRaises(HTTPException):start_run(self.start,self.connect)
    def test_expired_start(self):
        self.cur.fetchone.return_value=(1,9,'lightweight','PENDING','pending','DISPATCHING');self.cur.rowcount=0
        with self.assertRaises(HTTPException):start_run(self.start,self.connect)
    def test_recovery(self):
        recover_stale_runs(self.connect);self.assertIn('DISPATCH_LEASE_EXPIRED',self.cur.execute.call_args.args[0])
