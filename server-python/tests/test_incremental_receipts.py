import unittest
from unittest.mock import MagicMock
from uuid import uuid4
from fastapi import HTTPException
from app.run_ledger import AppendReceipt, Finish, append_receipt, finish_run, receipt_values

class IncrementalTests(unittest.TestCase):
    def setUp(self):
        self.scope=dict(runId=str(uuid4()),userId=1,mediaId=9,capability='test')
        self.raw=dict(receiptId=str(uuid4()),runId=self.scope['runId'],sequence=1,stage='LIGHTWEIGHT',toolName='get_analysis_history',mediaId=9,userId=1,status='SUCCESS',source='MCP',inputHash='a'*64,outputHash='b'*64,startedAt='2026-11-25T02:00:00Z',durationMs=2,budgetUsed=1,charged=True,evidenceCount=None,reason=None)
        self.body=AppendReceipt(**self.scope,receipt=self.raw)
        self.values=receipt_values(self.body.receipt)
        self.conn=MagicMock(); self.cur=self.conn.cursor.return_value; self.cur.rowcount=1
    def append(self,status='RUNNING',rows=(),lease=1,owner=1):
        self.cur.fetchone.side_effect=[(owner,9,status),(lease,)]; self.cur.fetchall.return_value=list(rows)
        return append_receipt(self.body,lambda:self.conn)
    def finish(self,rows=(),receipts=None,status='RUNNING'):
        self.cur.fetchone.side_effect=[(1,9,status,None),(1,)]; self.cur.fetchall.return_value=list(rows)
        body=Finish(**self.scope,status='SUCCEEDED',reason=None,criticPassed=None,summary=dict(budget={},usage={},cache={},connection={},receipts={},elapsedMs=10,durationLimitMs=1000),receipts=[self.raw] if receipts is None else receipts)
        return finish_run(body,lambda:self.conn)
    def inserted(self):
        return sum('INSERT INTO agent_tool_receipts' in call.args[0] for call in self.cur.execute.call_args_list)
    def test_append(self):
        self.assertEqual(self.append(),'RUNNING'); self.assertEqual(self.inserted(),1); self.conn.commit.assert_called_once()
    def test_exact_retry_after_finish(self):
        self.assertEqual(self.append('SUCCEEDED',[self.values]),'SUCCEEDED'); self.assertEqual(self.inserted(),0)
    def test_changed_receipt_conflict(self):
        row=list(self.values); row[10]=99
        with self.assertRaises(HTTPException): self.append(rows=[row])
        self.conn.rollback.assert_called_once(); self.assertEqual(self.inserted(),0)
    def test_terminal_new_receipt_rejected(self):
        with self.assertRaises(HTTPException): self.append('INTERRUPTED')
        self.assertEqual(self.inserted(),0)
    def test_expired(self):
        with self.assertRaises(HTTPException): self.append(lease=0)
        self.assertEqual(self.inserted(),0)
    def test_owner(self):
        with self.assertRaises(HTTPException): self.append(owner=2)
        self.assertEqual(self.inserted(),0)
    def test_finish_reconciles(self):
        self.assertEqual(self.finish([self.values]),'SUCCEEDED'); self.assertEqual(self.inserted(),0)
    def test_finish_fills_gap(self):
        self.assertEqual(self.finish(),'SUCCEEDED'); self.assertEqual(self.inserted(),1)
    def test_finish_missing_prior_rejected(self):
        with self.assertRaises(HTTPException): self.finish([self.values],[])
        self.conn.rollback.assert_called_once()
    def test_finish_cancelled_preserves_prior(self):
        self.assertEqual(self.finish([self.values],status='STOP_REQUESTED'),'CANCELLED'); self.assertEqual(self.inserted(),0)
if __name__=='__main__': unittest.main()
