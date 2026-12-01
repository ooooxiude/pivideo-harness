import unittest
from unittest.mock import MagicMock
from datetime import datetime
from uuid import uuid4
from fastapi import HTTPException
from app.run_ledger import read_runs, read_run_detail

class LedgerReadTests(unittest.TestCase):
    def setUp(self):
        self.run = uuid4()
        self.row = dict(run_id=str(self.run),media_id=9,execution_mode='lightweight',task_type='RESEARCH_MEMORY',skill='research-memory',status='SUCCEEDED',reason=None,critic_passed=None,started_at=datetime(2026,11,25,3),finished_at=datetime(2026,11,25,3,0,10),summary='{"usage":{"totalTokens":20}}')
        self.conn=MagicMock(); self.cur=self.conn.cursor.return_value
    def test_list_is_owner_and_media_scoped(self):
        self.cur.fetchall.return_value=[self.row]
        out=read_runs(1,9,10,lambda:self.conn)
        self.assertEqual(self.cur.execute.call_args.args[1],(1,9,10)); self.assertIn('user_id=%s AND media_id=%s',self.cur.execute.call_args.args[0]);self.assertEqual(out[0]['runId'],str(self.run)); self.assertNotIn('summary',out[0])
    def test_detail_is_owner_media_and_run_scoped(self):
        self.cur.fetchone.return_value=self.row;self.cur.fetchall.return_value=[]
        out=read_run_detail(1,9,self.run,lambda:self.conn)
        self.assertEqual(self.cur.execute.call_args_list[0].args[1],(1,9,str(self.run)));self.assertEqual(self.cur.execute.call_args_list[1].args[1],(str(self.run),));self.assertEqual(out['usage']['totalTokens'],20);self.assertEqual(out['ledgerStatus'],'CONFIRMED')
    def test_running_is_not_mislabeled_as_finished(self):
        self.cur.fetchone.return_value=dict(self.row,status='RUNNING',finished_at=None,summary=None)
        self.cur.fetchall.return_value=[]
        out=read_run_detail(1,9,self.run,lambda:self.conn)
        self.assertEqual(out['ledgerStatus'],'START_ONLY');self.assertEqual(out['toolReceipts'],[]);self.assertEqual(self.cur.execute.call_count,2)
    def test_other_owner_or_missing_run_is_not_disclosed(self):
        self.cur.fetchone.return_value=None
        with self.assertRaises(HTTPException) as e: read_run_detail(2,9,self.run,lambda:self.conn)
        self.assertEqual(e.exception.status_code,404);self.assertEqual(self.cur.execute.call_count,1)

if __name__=='__main__': unittest.main()
