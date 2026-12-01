"""Managed task cancellation/stream tests; no real services or model calls."""
import asyncio
import json
import unittest
from unittest.mock import MagicMock

from app.research_tasks import ResearchTasks, ResearchConflict, ResearchNotFound
from app.research_stream import stream_managed

ID = 'b4f9c751-4d89-4b20-9728-d7c1becbebe3'
D = 'a' * 64

class ResearchCancelTests(unittest.TestCase):
    def setUp(self):
        self.conn = MagicMock()
        self.cur = self.conn.cursor.return_value
        self.cur.rowcount = 1
        self.control = ResearchTasks(lambda: self.conn)

    def row(self, status='RUNNING', attempt=1, lease=True):
        return dict(task_id=ID,status=status,attempt=attempt,lease_valid=lease,goal_digest=D)

    def test_stop_signal_updates_only_matching_research_run(self):
        self.cur.fetchone.return_value = self.row('STOP_REQUESTED')
        self.assertEqual(self.control.agent_control(ID,3,9),'STOP_REQUESTED')
        sql,params = self.cur.execute.call_args.args
        self.assertIn("execution_mode='research'",sql)
        self.assertIn("status='RUNNING'",sql)
        self.assertEqual(params,(ID,3,9))
        self.conn.commit.assert_called_once()

    def test_agent_link_and_eligibility(self):
        self.cur.fetchone.return_value = self.row()
        self.assertEqual(self.control.agent_control(ID,3,9),'RUNNING')
        self.assertIn('agent_run_id',self.cur.execute.call_args.args[0])

    def test_agent_lease_expired(self):
        self.cur.fetchone.return_value = self.row(lease=False)
        self.assertEqual(self.control.agent_control(ID,3,9),'INELIGIBLE')
        self.assertEqual(self.cur.execute.call_count,1)

    def test_agent_wrong_owner(self):
        self.cur.fetchone.return_value = None
        with self.assertRaises(ResearchNotFound):
            self.control.agent_control(ID,4,9)
        self.assertEqual(self.cur.execute.call_count,1)

    def test_progress_after_stop_is_not_written(self):
        self.cur.fetchone.side_effect = [{'id':9}, self.row('STOP_REQUESTED')]
        with self.assertRaises(ResearchConflict):
            self.control.progress(ID,3,9,D,'PLAN_COMPLETED',{'tasks':['x']})
        self.assertEqual(self.cur.execute.call_count,2)
        self.conn.rollback.assert_called_once()

    def test_progress_wrong_goal_is_not_written(self):
        self.cur.fetchone.side_effect = [{'id':9},self.row()]
        with self.assertRaises(ResearchConflict):
            self.control.progress(ID,3,9,'b'*64,'PLAN_COMPLETED')
        self.assertEqual(self.cur.execute.call_count,2)

    def test_progress_only_intermediate_fields(self):
        self.cur.fetchone.side_effect = [{'id':9},self.row()]
        self.control.progress(ID,3,9,D,'PLAN_COMPLETED',{'tasks':['x']})
        self.assertEqual(self.cur.execute.call_args_list[-2].args[1][1],f'goal:{D}:plan')
        self.assertEqual(self.cur.execute.call_args_list[-1].args[1][1],f'goal:{D}:stage')
        self.conn.commit.assert_called_once()

    def test_read_completed_report_same_transaction(self):
        self.cur.fetchone.side_effect = [self.row('COMPLETED'),{'payload':'formal report','stage':'ANALYSIS_COMPLETED'}]
        view=self.control.read_view(3,9,D,ID)
        self.assertEqual(view['report_payload'],'formal report')
        self.assertIn('FOR UPDATE',self.cur.execute.call_args_list[0].args[0])
        self.assertEqual(self.cur.execute.call_args_list[1].args[1],(9,f'goal:{D}:result'))
        self.conn.commit.assert_called_once()

    def test_cancelled_view_never_loads_report(self):
        self.cur.fetchone.return_value=self.row('CANCELLED')
        self.assertEqual(self.control.read_view(3,9,D,ID)['status'],'CANCELLED')
        self.assertEqual(self.cur.execute.call_count,1)

    def test_view_rejects_wrong_goal(self):
        self.cur.fetchone.return_value=self.row()
        with self.assertRaises(ResearchNotFound): self.control.read_view(3,9,'b'*64,ID)
        self.assertEqual(self.cur.execute.call_count,1)

class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_stream_stop_to_cancelled(self):
        snapshots = iter([{'state':'PROCESSING','researchStatus':'STOP_REQUESTED','taskId':ID}, {'state':'CANCELLED','researchStatus':'CANCELLED','taskId':ID}])
        async def disconnected(): return False
        events = [item async for item in stream_managed({'state':'QUEUED','taskId':ID},lambda:next(snapshots),disconnected,interval=0)]
        decoded = [json.loads(item.split('data: ')[1]) for item in events]
        self.assertEqual([e['state'] for e in decoded],['QUEUED','PROCESSING','CANCELLED'])
        self.assertTrue(all(e['taskId']==ID for e in decoded))

    async def test_cancelled_initial_does_not_poll(self):
        async def disconnected(): return False
        snap=MagicMock()
        events=[e async for e in stream_managed({'state':'CANCELLED','taskId':ID},snap,disconnected,interval=0)]
        self.assertEqual(len(events),1)
        snap.assert_not_called()

if __name__=='__main__': unittest.main()
