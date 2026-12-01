import unittest
from uuid import uuid4
from unittest.mock import MagicMock
from fastapi import HTTPException
from pydantic import ValidationError
from app.run_ledger import Start, Finish, start_run, finish_run


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.scope = dict(runId=str(uuid4()), userId=1, mediaId=9, capability="test")
        self.summary = dict(budget={}, usage={}, cache={}, connection={}, receipts={}, elapsedMs=10, durationLimitMs=1000)
        self.receipt = dict(receiptId=str(uuid4()), runId=self.scope["runId"], sequence=1, stage="LIGHTWEIGHT", toolName="get_analysis_history", mediaId=9, userId=1, status="SUCCESS", source="MCP", inputHash="a"*64, outputHash="b"*64, startedAt="2026-11-25T02:00:00Z", durationMs=2, budgetUsed=1, charged=True, evidenceCount=None, reason=None)
        self.conn = MagicMock()
        self.cur = self.conn.cursor.return_value
        self.cur.rowcount = 1

    def finish(self, **changes):
        data = dict(**self.scope, status="SUCCEEDED", reason=None, criticPassed=None, summary=self.summary, receipts=[self.receipt])
        data.update(changes)
        return Finish.model_validate(data)

    def test_start(self):
        body = Start(**self.scope, executionMode="lightweight", taskType="RESEARCH_MEMORY", skill="research-memory")
        self.cur.fetchone.return_value = (1, 9, "lightweight", "RESEARCH_MEMORY", "research-memory", "RUNNING", 1)
        start_run(body, lambda: self.conn)
        self.conn.commit.assert_called_once()

    def test_finish_atomic(self):
        self.cur.fetchone.side_effect = [(1, 9, "RUNNING", None), (1,)]
        finish_run(self.finish(), lambda: self.conn)
        self.conn.commit.assert_called_once()
        self.assertEqual(self.cur.execute.call_count, 5)
        self.conn.rollback.assert_not_called()

    def test_rollback_on_insert_error(self):
        self.cur.fetchone.side_effect = [(1, 9, "RUNNING", None), (1,)]
        self.cur.execute.side_effect = [None, None, None, RuntimeError("insert failed")]
        with self.assertRaises(RuntimeError):
            finish_run(self.finish(), lambda: self.conn)
        self.conn.rollback.assert_called_once()
        self.conn.commit.assert_not_called()

    def test_owner_conflict(self):
        self.cur.fetchone.return_value = (2, 9, "RUNNING", None)
        with self.assertRaises(HTTPException):
            finish_run(self.finish(), lambda: self.conn)
        self.conn.commit.assert_not_called()

    def test_terminal_conflict(self):
        self.cur.fetchone.return_value = (1, 9, "SUCCEEDED", "other")
        with self.assertRaises(HTTPException):
            finish_run(self.finish(), lambda: self.conn)
        self.conn.rollback.assert_called_once()

    def test_exact_finish_retry(self):
        self.cur.fetchone.side_effect = [(1, 9, "RUNNING", None), (1,)]
        body = self.finish()
        finish_run(body, lambda: self.conn)
        digest = self.cur.execute.call_args.args[1][4]
        self.cur.reset_mock()
        self.cur.fetchone.side_effect = None
        self.cur.fetchone.return_value = (1, 9, "SUCCEEDED", digest)
        finish_run(body, lambda: self.conn)
        self.assertEqual(self.cur.execute.call_count, 1)

    def test_receipt_scope(self):
        self.receipt["mediaId"] = 10
        with self.assertRaises(ValidationError):
            self.finish()

    def test_duplicate_receipt(self):
        with self.assertRaises(ValidationError):
            self.finish(receipts=[self.receipt, self.receipt])

    def test_rejected_not_charged(self):
        self.receipt.update(status="REJECTED", source="NONE", outputHash=None, reason="TOOL_CALL_BUDGET_EXCEEDED")
        with self.assertRaises(ValidationError):
            self.finish()
        self.receipt["charged"] = False
        self.finish(status="FAILED", reason="TOOL_CALL_BUDGET_EXCEEDED")


if __name__ == "__main__":
    unittest.main()
