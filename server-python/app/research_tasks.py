"""MySQL research-task control primitives. Used by the unified research Worker.

Every operation owns a fresh connection; no Redis or model calls under row locks.
Never use a caller-provided user ID without authentication at the API boundary.
"""
from contextlib import contextmanager
import re
import json
import uuid

ACTIVE = ('QUEUED', 'RUNNING', 'STOP_REQUESTED')
TERMINAL = ('COMPLETED', 'FAILED', 'CANCELLED', 'INTERRUPTED')


class ResearchConflict(RuntimeError):
    pass


class ResearchNotFound(LookupError):
    pass


def _identity(value):
    return str(uuid.UUID(str(value)))


class ResearchTasks:
    def __init__(self, connect=None):
        if connect is None:
            from .database import connect_mysql
            connect = connect_mysql
        self.connect = connect

    @contextmanager
    def _tx(self):
        connection = self.connect()
        cursor = None
        try:
            connection.start_transaction(isolation_level='READ COMMITTED')
            cursor = connection.cursor(dictionary=True)
            yield cursor
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            try:
                if cursor is not None:
                    cursor.close()
            finally:
                connection.close()

    @staticmethod
    def _row(cursor, task_id, user_id, media_id):
        cursor.execute('SELECT *, lease_expires_at > UTC_TIMESTAMP(3) AS lease_valid '
                       'FROM research_tasks WHERE task_id=%s AND user_id=%s AND media_id=%s FOR UPDATE',
                       (_identity(task_id), user_id, media_id))
        row = cursor.fetchone()
        if row is None:
            raise ResearchNotFound('research task not found')
        return row

    @staticmethod
    def _check_media(cursor, user_id, media_id):
        cursor.execute('SELECT id FROM media_files WHERE id=%s AND user_id=%s FOR UPDATE', (media_id, user_id))
        if cursor.fetchone() is None:
            raise ResearchNotFound('media not found')

    def register(self, task_id, user_id, media_id, digest, *, reuse_report=False):
        task_id = _identity(task_id)
        if type(user_id) is not int or type(media_id) is not int or min(user_id, media_id) <= 0:
            raise ValueError('invalid owner')
        if not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
            raise ValueError('invalid digest')
        try:
            with self._tx() as c:
                self._check_media(c, user_id, media_id)
                if reuse_report:
                    # The same media lock serializes this check with final publication.
                    c.execute("SELECT payload FROM agent_checkpoints WHERE media_id=%s AND checkpoint_key=%s",
                              (media_id, f"goal:{digest}:result"))
                    existing = c.fetchone()
                    if existing is not None and existing['payload'] is not None:
                        from .analysis_checkpoints import parse_agent_state
                        parsed = parse_agent_state(existing['payload'])
                        if parsed is not None and parsed.get('result') is not None:
                            return None
                c.execute("INSERT INTO research_tasks(task_id,user_id,media_id,goal_digest,status,created_at,lease_expires_at) "
                          "VALUES(%s,%s,%s,%s,'QUEUED',UTC_TIMESTAMP(3),TIMESTAMPADD(SECOND,21600,UTC_TIMESTAMP(3)))",
                          (task_id,user_id,media_id,digest))
        except Exception as exc:
            if getattr(exc, 'errno', None) == 1062:
                raise ResearchConflict('task ID or active goal already registered') from exc
            raise
        return task_id

    def claim(self, task_id, user_id, media_id, digest):
        with self._tx() as c:
            row = self._row(c, task_id, user_id, media_id)
            if row['goal_digest'] != digest:
                raise ResearchConflict('message digest mismatch')
            if row['status'] != 'QUEUED' or not row['lease_valid']:
                return None
            c.execute("UPDATE research_tasks SET status='RUNNING',attempt=attempt+1,started_at=UTC_TIMESTAMP(3),"
                      "last_heartbeat_at=UTC_TIMESTAMP(3),lease_expires_at=TIMESTAMPADD(SECOND,90,UTC_TIMESTAMP(3)) "
                      "WHERE task_id=%s", (_identity(task_id),))
            return row['attempt'] + 1

    def stop(self, task_id, user_id, media_id):
        with self._tx() as c:
            row = self._row(c, task_id, user_id, media_id)
            status = row['status']
            if status == 'QUEUED':
                c.execute("UPDATE research_tasks SET status='CANCELLED',reason='USER_CANCELLED',"
                          "stop_requested_at=UTC_TIMESTAMP(3),finished_at=UTC_TIMESTAMP(3) WHERE task_id=%s", (_identity(task_id),))
                return 'CANCELLED'
            if status == 'RUNNING':
                c.execute("UPDATE research_tasks SET status='STOP_REQUESTED',reason='USER_CANCELLED',"
                          "stop_requested_at=UTC_TIMESTAMP(3) WHERE task_id=%s", (_identity(task_id),))
                return 'STOP_REQUESTED'
            if status in ('STOP_REQUESTED','CANCELLED'):
                return status
            raise ResearchConflict('task already terminal')

    def heartbeat(self, task_id, user_id, media_id, attempt):
        with self._tx() as c:
            row = self._row(c, task_id, user_id, media_id)
            if row['attempt'] != attempt:
                raise ResearchConflict('stale attempt')
            if row['status'] == 'RUNNING':
                if not row['lease_valid']:
                    raise ResearchConflict('lease expired')
                c.execute('UPDATE research_tasks SET last_heartbeat_at=UTC_TIMESTAMP(3),'
                          'lease_expires_at=TIMESTAMPADD(SECOND,90,UTC_TIMESTAMP(3)) WHERE task_id=%s', (_identity(task_id),))
            return row['status']

    def finish_without_report(self, task_id, user_id, media_id, attempt, *, failure_reason="WORKER_FAILED"):
        """Acknowledge cancellation or terminal execution failure; never publish."""
        with self._tx() as c:
            row = self._row(c, task_id, user_id, media_id)
            if row['attempt'] != attempt:
                raise ResearchConflict('stale attempt')
            if row['status'] in ('CANCELLED','FAILED'):
                return row['status']
            if row['status'] not in ('RUNNING','STOP_REQUESTED') or not row['lease_valid']:
                raise ResearchConflict('not an active execution')
            status = 'CANCELLED' if row['status'] == 'STOP_REQUESTED' else 'FAILED'
            reason = 'USER_CANCELLED' if status == 'CANCELLED' else failure_reason
            if reason not in ('USER_CANCELLED', 'WORKER_FAILED', 'TOOL_CALL_BUDGET_EXCEEDED', 'TOKEN_BUDGET_EXCEEDED', 'COST_BUDGET_EXCEEDED', 'INVALID_MODEL_USAGE', 'ANALYSIS_BUDGET_EXCEEDED', 'INVALID_STRUCTURED_OUTPUT', 'DEADLINE'):
                raise ValueError('invalid research failure reason')
            c.execute('UPDATE research_tasks SET status=%s,reason=%s,finished_at=UTC_TIMESTAMP(3) WHERE task_id=%s',
                      (status,reason,_identity(task_id)))
            return status

    def recover_expired(self, limit=100):
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError('invalid limit')
        with self._tx() as c:
            c.execute("UPDATE research_tasks SET reason=CASE status WHEN 'QUEUED' THEN 'QUEUE_EXPIRED' "
                      "WHEN 'STOP_REQUESTED' THEN 'STOP_LEASE_EXPIRED' ELSE 'LEASE_EXPIRED' END, "
                      "status='INTERRUPTED',finished_at=UTC_TIMESTAMP(3) "
                      "WHERE status IN ('QUEUED','RUNNING','STOP_REQUESTED') AND lease_expires_at<=UTC_TIMESTAMP(3) "
                      "ORDER BY lease_expires_at,task_id LIMIT %s", (limit,))
            return c.rowcount

    def publish(self, task_id, user_id, media_id, attempt, digest, write_report):
        """Run a SQL-only callback using this cursor, then commit COMPLETED atomically.

        Callback MUST NOT commit, access another connection, call Redis, or publish events.
        The caller must validate result content before invoking this method.
        """
        with self._tx() as c:
            # Same media -> task lock order as register.
            self._check_media(c,user_id,media_id)
            row = self._row(c,task_id,user_id,media_id)
            if (row['status'] != 'RUNNING' or row['attempt'] != attempt or not row['lease_valid']
                    or row['goal_digest'] != digest):
                raise ResearchConflict('report publication denied')
            write_report(c)
            c.execute("UPDATE research_tasks SET status='COMPLETED',reason=NULL,finished_at=UTC_TIMESTAMP(3) "
                      "WHERE task_id=%s AND lease_expires_at>UTC_TIMESTAMP(3)", (_identity(task_id),))
            if c.rowcount != 1:
                raise ResearchConflict('lease expired during publication')
            return 'COMPLETED'

    def agent_control(self, task_id, user_id, media_id):
        """Observe execution eligibility and reflect a confirmed stop in the agent ledger.

        Task -> run lock order; no reverse lock acquisition in the run ledger.
        The business report barrier remains authoritative, not the agent terminal state.
        """
        with self._tx() as c:
            row = self._row(c, task_id, user_id, media_id)
            status = row['status']
            # Bind only an existing scoped research run, including stop-before-first-check.
            if row['attempt'] == 1 and (status in ('STOP_REQUESTED', 'CANCELLED') or
                                       (status == 'RUNNING' and row['lease_valid'])):
                c.execute("UPDATE research_tasks SET agent_run_id=%s WHERE task_id=%s AND agent_run_id IS NULL "
                          "AND EXISTS (SELECT 1 FROM agent_runs WHERE run_id=%s AND user_id=%s AND media_id=%s "
                          "AND execution_mode='research')",
                          (_identity(task_id), _identity(task_id), _identity(task_id), user_id, media_id))
            if status in ('STOP_REQUESTED', 'CANCELLED'):
                c.execute("UPDATE agent_runs SET status='STOP_REQUESTED',reason='USER_CANCELLED' "
                          "WHERE run_id=%s AND user_id=%s AND media_id=%s AND execution_mode='research' "
                          "AND status='RUNNING'", (_identity(task_id), user_id, media_id))
                return 'STOP_REQUESTED'
            if status == 'RUNNING' and row['lease_valid'] and row['attempt'] == 1:
                return 'RUNNING'
            return 'INELIGIBLE'

    def progress(self, task_id, user_id, media_id, digest, stage, plan=None):
        """Fence intermediate progress too; it must never revive a cancelled task."""
        from .analysis_checkpoints import STAGES
        if stage not in STAGES:
            raise ValueError('unknown progress stage')
        with self._tx() as c:
            self._check_media(c, user_id, media_id)
            row = self._row(c, task_id, user_id, media_id)
            if (row['status'] != 'RUNNING' or row['attempt'] != 1 or not row['lease_valid']
                    or row['goal_digest'] != digest):
                raise ResearchConflict('progress denied')
            sql = ("INSERT INTO agent_checkpoints(media_id,checkpoint_key,stage,payload) "
                   "VALUES(%s,%s,%s,%s) ON DUPLICATE KEY UPDATE stage=VALUES(stage),"
                   "payload=VALUES(payload),updated_at=CURRENT_TIMESTAMP(3)")
            if plan is not None:
                c.execute(sql,(media_id,f'goal:{digest}:plan',stage,json.dumps(plan,ensure_ascii=False)))
            c.execute(sql,(media_id,f'goal:{digest}:stage',stage,None))

    def read_view(self, user_id, media_id, digest, task_id=None):
        """Read task + formal report under the same task lock; no stale repo snapshot."""
        with self._tx() as c:
            if task_id:
                row = self._row(c,task_id,user_id,media_id)
                if row['goal_digest'] != digest:
                    raise ResearchNotFound('research task not found')
            else:
                c.execute('SELECT * FROM research_tasks WHERE user_id=%s AND media_id=%s AND goal_digest=%s '
                          'ORDER BY created_at DESC,task_id DESC LIMIT 1 FOR UPDATE',(user_id,media_id,digest))
                row = c.fetchone()
                if row is None:
                    return None
            field = 'result' if row['status']=='COMPLETED' else 'stage' if row['status']=='RUNNING' else None
            if field:
                c.execute('SELECT payload,stage FROM agent_checkpoints WHERE media_id=%s AND checkpoint_key=%s',
                          (media_id,f'goal:{digest}:{field}'))
                checkpoint = c.fetchone() or {}
                return {**row,'report_payload':checkpoint.get('payload'),'progress_stage':checkpoint.get('stage')}
            return row

    def get(self, task_id, user_id, media_id):
        with self._tx() as c:
            return self._row(c, task_id, user_id, media_id)

    def latest(self, user_id, media_id, digest):
        with self._tx() as c:
            c.execute('SELECT * FROM research_tasks WHERE user_id=%s AND media_id=%s AND goal_digest=%s '
                      'ORDER BY created_at DESC,task_id DESC LIMIT 1', (user_id, media_id, digest))
            return c.fetchone()

    def fail_queued_dispatch(self, task_id, user_id, media_id, reason='DISPATCH_UNCONFIRMED'):
        with self._tx() as c:
            row = self._row(c, task_id, user_id, media_id)
            if row['status'] != 'QUEUED':
                return row['status']
            c.execute("UPDATE research_tasks SET status='FAILED',reason=%s,finished_at=UTC_TIMESTAMP(3) "
                      "WHERE task_id=%s", (reason, _identity(task_id)))
            return 'FAILED'
