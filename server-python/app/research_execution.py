"""Unified research execution path.

RocketMQ remains at-least-once. A claimed attempt is never automatically replayed.
Only the SQL transaction can publish a new report. Redis is a projection, not authority.
"""
import json
import logging
import os
import threading
import uuid
from contextlib import ExitStack

from .research_tasks import ResearchTasks, ResearchConflict, ResearchNotFound, TERMINAL

logger = logging.getLogger(__name__)

FAILURE_MESSAGES = {
    'TOOL_CALL_BUDGET_EXCEEDED': '工具调用次数已达到上限，请缩小研究目标后重试。',
    'TOKEN_BUDGET_EXCEEDED': '模型 Token 消耗已达到上限，请缩小研究目标后重试。',
    'COST_BUDGET_EXCEEDED': '模型成本已达到上限。',
    'INVALID_MODEL_USAGE': '模型用量无法可靠核算，任务已停止。',
    'DEADLINE': '研究执行时间已达到上限，请缩小研究目标后重试。',
    'ANALYSIS_BUDGET_EXCEEDED': '研究已达到时间或用量限制，请缩小研究目标后重试。',
    'INVALID_STRUCTURED_OUTPUT': '模型结构化输出校验失败，请重新提交。',
}



def require_pi():
    if os.getenv('AGENT_RUNTIME', 'pi').strip().lower() != 'pi':
        raise RuntimeError('managed research currently requires AGENT_RUNTIME=pi')


def submit_managed(service, media_id, goal, mode, user_id, content_hash):
    from .analysis_submit import AnalysisSubmitError, goal_digest, acquire_rate_permit
    try:
        require_pi()
    except RuntimeError as exc:
        raise AnalysisSubmitError(503, str(exc)) from exc
    digest = goal_digest(goal, mode)
    control = ResearchTasks()
    if not (acquire_rate_permit(service.redis, f'limit:ai:user:{user_id}', 5)
            and acquire_rate_permit(service.redis, 'limit:ai:global', 30)):
        raise AnalysisSubmitError(429, '系统繁忙，请稍后再试')
    task_id = str(uuid.uuid4())
    try:
        if control.register(task_id, user_id, media_id, digest, reuse_report=True) is None:
            return 200
    except ResearchConflict as exc:
        raise AnalysisSubmitError(409, '相同视频和分析目标正在处理中') from exc
    try:
        service.task_id = task_id
        service.publisher_factory().publish(dict(taskId=task_id, userId=user_id, mediaId=media_id,
            action='START_ANALYSIS', userGoal=goal, mode=mode, contentHash=content_hash))
    except Exception as exc:
        # Delivery can be ambiguous. Fail an unclaimed task only; never overwrite RUNNING.
        try:
            status = control.fail_queued_dispatch(task_id, user_id, media_id)
        except Exception:
            logger.exception('research_dispatch_unconfirmed task_id=%s', task_id)
            raise AnalysisSubmitError(503, '任务投递状态未确认，请查询研究状态') from exc
        if status in ('RUNNING', 'COMPLETED', 'STOP_REQUESTED', 'CANCELLED'):
            return 202
        raise AnalysisSubmitError(503, '任务投递未确认，请查询研究状态后重试') from exc
    # No queued pubsub event after broker acknowledgement: it could overtake completion.
    logger.info('research_registered task_id=%s media_id=%s', task_id, media_id)
    return 202


class ExecutionLease:
    def __init__(self, control, identity, attempt, interval=10):
        self.control, self.identity, self.attempt = control, identity, attempt
        self.interval = interval
        self.done, self.lost = threading.Event(), threading.Event()
        self.thread = None

    def check(self):
        if self.lost.is_set():
            raise ResearchConflict('research lease unconfirmed')
        if self.control.heartbeat(*self.identity, self.attempt) != 'RUNNING':
            self.lost.set()
            raise ResearchConflict('research execution stopped')

    def _renew(self):
        while not self.done.wait(self.interval):
            try:
                self.check()
            except Exception:
                self.lost.set()
                logger.warning('research_lease_lost task_id=%s', self.identity[0])
                return

    def __enter__(self):
        self.thread = threading.Thread(target=self._renew, name='research-heartbeat', daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.done.set()
        self.thread.join(timeout=1)


def write_report_sql(cursor, media_id, digest, payload, markdown, transcript):
    """SQL only: same cursor and transaction as ResearchTasks.publish()."""
    sql = ('INSERT INTO agent_checkpoints(media_id, checkpoint_key, stage, payload) '
           'VALUES(%s,%s,%s,%s) ON DUPLICATE KEY UPDATE stage=VALUES(stage), '
           'payload=VALUES(payload), updated_at=CURRENT_TIMESTAMP(3)')
    state = json.loads(payload)
    passed = (state.get('critique') or {}).get('passed') is True
    cursor.execute(sql, (media_id, f'goal:{digest}:plan', 'PLAN_COMPLETED',
                         json.dumps(state['plan'],ensure_ascii=False)))
    cursor.execute(sql, (media_id, f'goal:{digest}:criticState', 'CRITIC_PASSED' if passed else 'CRITIC_RETRY_REQUIRED', payload))
    cursor.execute(sql, (media_id, f'goal:{digest}:result', 'ANALYSIS_COMPLETED', payload))
    cursor.execute(sql, (media_id, f'goal:{digest}:stage', 'COMPLETED', None))
    if transcript is None:
        cursor.execute('UPDATE media_files SET ai_summary=%s WHERE id=%s', (markdown, media_id))
    else:
        cursor.execute("UPDATE media_files SET ai_summary=%s, transcript_text=CASE WHEN "
                       "transcript_text IS NULL OR TRIM(transcript_text)='' THEN %s "
                       "ELSE transcript_text END WHERE id=%s", (markdown, transcript, media_id))


def managed_process(processor, message):
    from .analysis_submit import normalize_goal, normalize_mode, goal_digest
    from .analysis_worker import _content_hash
    from .analysis_status import result_to_markdown, CRITIC_WARNING
    from .analysis_checkpoints import parse_agent_state
    from .agent_loop import valid_result
    from .agent_budget import AgentBudget, BudgetExceeded
    from .agent_trace import SearchTrace
    from .media import invalidate_media_list
    from .pi_agent import PiAgentClient, PiCapabilityService, PiBudgetError, PiOutputError
    from .video_agent_harness import VideoAgentHarness

    require_pi()
    control = ResearchTasks()
    # Malformed or mismatched envelopes never mutate goal state.
    try:
        task_id = str(uuid.UUID(str(message['taskId'])))
        user_id, media_id = message['userId'], message['mediaId']
        if type(user_id) is not int or type(media_id) is not int or min(user_id, media_id) <= 0:
            raise ValueError('invalid owner')
        if message['action'] != 'START_ANALYSIS':
            raise ValueError('invalid managed action')
        goal, mode = normalize_goal(message['userGoal']), normalize_mode(message['mode'])
        digest = goal_digest(goal, mode)
        identity = (task_id, user_id, media_id)
        row = control.get(*identity)
        if row['goal_digest'] != digest:
            raise ResearchConflict('message digest mismatch')
    except (KeyError, TypeError, AttributeError, ValueError, ResearchNotFound, ResearchConflict) as exc:
        processor._dead_letter(message, 1, exc, poison=True)
        return
    if row['status'] in TERMINAL:
        logger.info('research_duplicate_terminal task_id=%s status=%s', task_id, row['status'])
        return
    if row['status'] != 'QUEUED':
        # Keep broker offset pending until the current owner reaches terminal state.
        raise ResearchConflict('research attempt already active')
    media = processor.repository.get_by_id(media_id)
    if media is None or media['user_id'] != user_id:
        control.fail_queued_dispatch(*identity, reason='MEDIA_UNAVAILABLE')
        return
    # Use canonical media hash from SQL, not a broker-provided hash for cross-video reuse.
    content_hash = _content_hash({'mediaId': media_id, 'contentHash': media.get('content_hash')})
    with ExitStack() as stack:
        redis_lease = stack.enter_context(processor.lease_factory(processor.redis, f'lock:analysis:media-{media_id}:{digest}'))
        attempt = control.claim(*identity, digest)
        if attempt is None:
            if control.get(*identity)['status'] in TERMINAL:
                return
            raise ResearchConflict('research claim unavailable')
        logger.info('research_claimed task_id=%s attempt=%s', task_id, attempt)
        lease = stack.enter_context(ExecutionLease(control, identity, attempt))
        trace = None
        committed = False
        try:
            lease.check()
            trace = SearchTrace(processor.redis, media_id, goal, mode)
            control.progress(*identity, digest, 'VIDEO_CONTEXT')
            processor.checkpoints._evict(f'agent:checkpoint:{media_id}:goal:{digest}', 'stage')
            processor._event(media_id, digest, 'PROCESSING', 'VIDEO_CONTEXT', '正在准备视频材料')
            context = processor._context(media_id, media['file_path'], content_hash, trace)
            lease.check()
            if redis_lease is not None:
                redis_lease.check()
            control.progress(*identity, digest, 'AGENT_LOOP')
            processor.checkpoints._evict(f'agent:checkpoint:{media_id}:goal:{digest}', 'stage')
            processor._event(media_id, digest, 'PROCESSING', 'AGENT_LOOP', '正在检索证据并生成分析结果')
            with AgentBudget(trace):
                state = VideoAgentHarness(processor.checkpoints, PiAgentClient, PiCapabilityService).run(
                    {**context, 'userGoal': goal}, media_id, user_id, mode, trace, research_task_id=task_id)
            payload = json.dumps(state, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            if not parse_agent_state(payload) or state['goal'] != goal or not valid_result(state.get('result'), mode):
                raise ValueError('invalid final result')
            markdown = result_to_markdown(state['result'])
            transcript = '\n'.join(s['transcript'].strip() for s in context.get('segments', []) if s.get('transcript', '').strip())
            lease.check()
            if redis_lease is not None:
                redis_lease.check()
            control.publish(*identity, attempt, digest,
                lambda c: write_report_sql(c, media_id, digest, payload, markdown, transcript))
            committed = True
            logger.info('research_published task_id=%s attempt=%s', task_id, attempt)
        except Exception as exc:
            # A lost commit acknowledgement must not be rewritten to FAILED.
            row = control.get(*identity)
            if row['status'] == 'COMPLETED':
                # Redelivery/status readers can recover the committed report; no fabricated result.
                raise
            if row['status'] not in TERMINAL:
                failure_reason = (exc.reason if isinstance(exc, PiBudgetError) else
                                  'ANALYSIS_BUDGET_EXCEEDED' if isinstance(exc, BudgetExceeded) else
                                  'INVALID_STRUCTURED_OUTPUT' if isinstance(exc, PiOutputError) else 'WORKER_FAILED')
                status = control.finish_without_report(*identity, attempt, failure_reason=failure_reason)
            else:
                status = row['status']
            logger.warning('research_execution_ended task_id=%s status=%s error=%s', task_id, status, type(exc).__name__)
            reason = '研究已取消' if status == 'CANCELLED' else FAILURE_MESSAGES.get(control.get(*identity).get('reason'), '研究未完成，请重新提交')
            latest = control.latest(user_id, media_id, digest)
            if latest and latest['task_id'] == task_id:
                processor._event(media_id, digest, 'CANCELLED' if status == 'CANCELLED' else 'FAILED', None if status == 'CANCELLED' else 'FAILED', reason)
            return
        finally:
            if trace is not None:
                trace.flush()
        if committed:
            # Only after SQL commit. Cache failure is not execution failure.
            try:
                key = f'agent:checkpoint:{media_id}:goal:{digest}'
                for field in ('result','stage','plan','criticState'):
                    processor.checkpoints._evict(key, field)
                invalidate_media_list(processor.redis, user_id)
            except Exception:
                logger.warning('research_cache_invalidation_failed task_id=%s', task_id)
            passed = (state.get('critique') or {}).get('passed') is True
            processor._event(media_id, digest, 'COMPLETED', 'COMPLETED', '任务完成' if passed else CRITIC_WARNING,
                markdown if passed else '> **结果提示：** ' + CRITIC_WARNING + '\n\n' + markdown)


def managed_status(service, media_id, digest, task_id=None):
    """Return None for historical goals without a managed task."""
    from .analysis_status import task_status, result_to_markdown, CRITIC_WARNING, STAGE_MESSAGES
    from .analysis_checkpoints import parse_agent_state
    media = service.checkpoints.repository.get_by_id(media_id)
    if media is None:
        return None
    control = ResearchTasks()
    row = control.read_view(media['user_id'], media_id, digest, task_id)
    if row is not None and row['goal_digest'] != digest:
        raise ResearchNotFound('research task not found')
    if row is None:
        return None
    status = row['status']
    if status == 'COMPLETED':
        payload = row.get('report_payload')
        result = parse_agent_state(payload) if payload is not None else None
        if not result or not result.get('result'):
            raise RuntimeError('completed research report missing')
        markdown = result_to_markdown(result['result'])
        passed = (result.get('critique') or {}).get('passed') is True
        view = task_status('COMPLETED', '任务完成' if passed else CRITIC_WARNING,
                           markdown if passed else '> **结果提示：** ' + CRITIC_WARNING + '\n\n' + markdown)
    elif status == 'QUEUED':
        view = task_status('QUEUED', '任务已进入异步分析队列')
    elif status == 'RUNNING':
        stage = row.get('progress_stage')
        view = {**task_status('PROCESSING', STAGE_MESSAGES.get(stage, '正在分析视频')), 'stage':stage}
    elif status == 'STOP_REQUESTED':
        view = task_status('PROCESSING', '正在停止研究')
    elif status == 'CANCELLED':
        view = task_status('CANCELLED', '研究已取消，可以重新提交')
    else:
        view = task_status('FAILED', FAILURE_MESSAGES.get(row.get('reason'), '研究未完成，请重新提交'))
    return {**view, 'taskId': row['task_id'], 'researchStatus': status, 'attempt': row['attempt']}
