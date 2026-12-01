import unittest
from unittest.mock import MagicMock
from app.research_tasks import ResearchTasks, ResearchConflict, ResearchNotFound

ID = 'b4f9c751-4d89-4b20-9728-d7c1becbebe3'
DIGEST = 'a' * 64


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.conn = MagicMock()
        self.c = self.conn.cursor.return_value
        self.c.rowcount = 1
        self.service = ResearchTasks(lambda: self.conn)

    def row(self, status='RUNNING', attempt=1, lease=True):
        return dict(status=status, attempt=attempt, lease_valid=lease, goal_digest=DIGEST)

    def test_register(self):
        self.c.fetchone.return_value = {'id': 9}
        self.assertEqual(self.service.register(ID, 1, 9, DIGEST), ID)
        self.assertIn('INSERT INTO research_tasks', self.c.execute.call_args.args[0])
        self.conn.commit.assert_called_once()

    def test_duplicate_register(self):
        class Duplicate(Exception):
            errno = 1062
        self.c.fetchone.return_value = {'id': 9}
        self.c.execute.side_effect = [None, Duplicate()]
        with self.assertRaises(ResearchConflict):
            self.service.register(ID, 1, 9, DIGEST)
        self.conn.rollback.assert_called_once()

    def test_claim(self):
        self.c.fetchone.return_value = self.row('QUEUED', 0)
        self.assertEqual(self.service.claim(ID, 1, 9, DIGEST), 1)
        self.assertIn('attempt=attempt+1', self.c.execute.call_args.args[0])

    def test_duplicate_claim(self):
        self.c.fetchone.return_value = self.row()
        self.assertIsNone(self.service.claim(ID, 1, 9, DIGEST))
        self.assertEqual(self.c.execute.call_count, 1)

    def test_mismatched_message(self):
        self.c.fetchone.return_value = self.row('QUEUED', 0)
        with self.assertRaises(ResearchConflict):
            self.service.claim(ID, 1, 9, 'b'*64)

    def test_stop_queued(self):
        self.c.fetchone.return_value = self.row('QUEUED', 0)
        self.assertEqual(self.service.stop(ID, 1, 9), 'CANCELLED')

    def test_stop_running(self):
        self.c.fetchone.return_value = self.row()
        self.assertEqual(self.service.stop(ID, 1, 9), 'STOP_REQUESTED')

    def test_stop_duplicate(self):
        self.c.fetchone.return_value = self.row('STOP_REQUESTED')
        self.assertEqual(self.service.stop(ID, 1, 9), 'STOP_REQUESTED')
        self.assertEqual(self.c.execute.call_count, 1)

    def test_stop_completed(self):
        self.c.fetchone.return_value = self.row('COMPLETED')
        with self.assertRaises(ResearchConflict):
            self.service.stop(ID, 1, 9)

    def test_owner_not_found(self):
        self.c.fetchone.return_value = None
        with self.assertRaises(ResearchNotFound):
            self.service.stop(ID, 2, 9)
        self.assertEqual(self.c.execute.call_args.args[1], (ID, 2, 9))

    def test_heartbeat(self):
        self.c.fetchone.return_value = self.row()
        self.assertEqual(self.service.heartbeat(ID, 1, 9, 1), 'RUNNING')
        self.assertIn('TIMESTAMPADD', self.c.execute.call_args.args[0])

    def test_stopping_no_renewal(self):
        self.c.fetchone.return_value = self.row('STOP_REQUESTED')
        self.assertEqual(self.service.heartbeat(ID, 1, 9, 1), 'STOP_REQUESTED')
        self.assertEqual(self.c.execute.call_count, 1)

    def test_expired_lease(self):
        self.c.fetchone.return_value = self.row(lease=False)
        with self.assertRaises(ResearchConflict):
            self.service.heartbeat(ID, 1, 9, 1)

    def test_stale_attempt(self):
        self.c.fetchone.return_value = self.row(attempt=2)
        with self.assertRaises(ResearchConflict):
            self.service.heartbeat(ID, 1, 9, 1)

    def test_cancel_acknowledgment(self):
        self.c.fetchone.return_value = self.row('STOP_REQUESTED')
        self.assertEqual(self.service.finish_without_report(ID, 1, 9, 1), 'CANCELLED')

    def test_recover(self):
        self.c.rowcount = 3
        self.assertEqual(self.service.recover_expired(), 3)
        self.assertIn('lease_expires_at<=UTC_TIMESTAMP', self.c.execute.call_args.args[0])

    def test_publish(self):
        self.c.fetchone.side_effect = [{'id':9}, self.row()]
        writer = MagicMock()
        self.assertEqual(self.service.publish(ID, 1, 9, 1, DIGEST, writer), 'COMPLETED')
        writer.assert_called_once_with(self.c)
        self.conn.commit.assert_called_once()

    def test_publish_after_stop(self):
        self.c.fetchone.side_effect = [{'id':9}, self.row('STOP_REQUESTED')]
        writer = MagicMock()
        with self.assertRaises(ResearchConflict):
            self.service.publish(ID, 1, 9, 1, DIGEST, writer)
        writer.assert_not_called()
        self.conn.rollback.assert_called_once()

    def test_publish_stale_attempt(self):
        self.c.fetchone.side_effect = [{'id':9}, self.row(attempt=2)]
        writer = MagicMock()
        with self.assertRaises(ResearchConflict):
            self.service.publish(ID, 1, 9, 1, DIGEST, writer)
        writer.assert_not_called()

    def test_publish_rollback(self):
        self.c.fetchone.side_effect = [{'id':9}, self.row()]
        with self.assertRaises(ValueError):
            self.service.publish(ID, 1, 9, 1, DIGEST, MagicMock(side_effect=ValueError('write failed')))
        self.conn.rollback.assert_called_once()
        self.conn.commit.assert_not_called()

    def test_publish_expired_during_write(self):
        self.c.fetchone.side_effect = [{'id':9}, self.row()]
        self.c.rowcount = 0
        with self.assertRaises(ResearchConflict):
            self.service.publish(ID, 1, 9, 1, DIGEST, MagicMock())
        self.conn.rollback.assert_called_once()


if __name__ == '__main__':
    unittest.main()
