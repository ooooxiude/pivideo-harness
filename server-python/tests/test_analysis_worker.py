import copy
import json
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from app.analysis_checkpoints import AnalysisCheckpoints
from app.analysis_submit import goal_digest


class Redis:
    def __init__(self):
        self.values, self.hashes, self.events = {}, {}, []

    def get(self, key): return self.values.get(key)
    def set(self, key, value, **kwargs): self.values[key] = str(value); return True
    def delete(self, *keys):
        for key in keys:
            self.values.pop(key, None); self.hashes.pop(key, None)
    def incr(self, key):
        value = int(self.values.get(key, 0)) + 1
        self.values[key] = str(value)
        return value
    def expire(self, *args): return True
    def hget(self, key, field): return self.hashes.get(key, {}).get(field)
    def hset(self, key, mapping): self.hashes.setdefault(key, {}).update(mapping)
    def hdel(self, key, field): self.hashes.get(key, {}).pop(field, None)
    def sadd(self, *args): return 1
    def publish(self, channel, payload): self.events.append(json.loads(payload))


class Repository:
    def __init__(self):
        self.media = {8: {"id": 8, "user_id": 3, "file_path": "http://minio/video.mp4"}}
        self.payloads, self.stages, self.updates, self.failures = {}, {}, [], []

    def get_by_id(self, media_id): return self.media.get(media_id)
    def get_checkpoint_payload(self, media_id, key): return self.payloads.get((media_id, key))
    def get_checkpoint_stage(self, media_id, key): return self.stages.get((media_id, key))
    def upsert_checkpoint(self, media_id, key, stage, payload, stage_checkpoint_key=None):
        self.payloads[media_id, key], self.stages[media_id, key] = payload, stage
        if stage_checkpoint_key: self.stages[media_id, stage_checkpoint_key] = stage
    def delete_checkpoint(self, media_id, key): self.payloads.pop((media_id, key), None)
    def delete_checkpoints(self, media_id):
        self.payloads = {key: value for key, value in self.payloads.items() if key[0] != media_id}
        self.stages = {key: value for key, value in self.stages.items() if key[0] != media_id}
    def apply_revision(self, media_id, digest, marker):
        for key in list(self.payloads):
            if key[0] == media_id and key[1].startswith(f"goal:{digest}:"): del self.payloads[key]
        self.upsert_checkpoint(media_id, f"revision:{digest}", "REVISION_APPLIED", json.dumps(marker))
        if marker.get("plan"):
            self.upsert_checkpoint(media_id, f"goal:{digest}:plan", "REVISION_APPLIED", json.dumps(marker["plan"]))
    def update_analysis(self, *args): self.updates.append(args); return True
    def record_failure(self, *args): self.failures.append(args)


CONTEXT = {"source": "http://minio/video.mp4", "userGoal": "", "segments": [
    {"startMs": 0, "endMs": 60000, "transcript": "视频原始证据", "ocrTexts": [], "evidenceFrames": []}]}
STATE = {"goal": "总结", "round": 1, "result": {
    "title": "视频摘要", "conclusions": ["结论"], "evidence": [{"timestampMs": 0, "source": "ASR", "content": "视频原始证据", "claim": "结论"}],
    "suggestions": [], "sections": []}, "critique": {"passed": True}}
MESSAGE = {"mediaId": 8, "action": "START_ANALYSIS", "userGoal": "总结", "contentHash": "a" * 32, "mode": "GENERAL"}
DIGEST = goal_digest("总结", "GENERAL")


@pytest.fixture
def worker():
    from app.analysis_worker import AnalysisProcessor
    redis, repository, published = Redis(), Repository(), []
    builder = SimpleNamespace(build=lambda *args: copy.deepcopy(CONTEXT), delete_evidence_frames=lambda _: None)
    processor = AnalysisProcessor(repository, redis, builder,
        publisher_factory=lambda: SimpleNamespace(publish=published.append), failed_repository=repository,
        lease_factory=lambda *args, **kwargs: nullcontext(),
        cleanup=repository.delete_checkpoints,
        pipeline=lambda context, media_id, mode, trace: copy.deepcopy(STATE))
    return processor, redis, repository, published


def test_pi_format_failure_is_not_replayed_as_a_whole_task(worker):
    from app.pi_agent import PiOutputError
    processor, redis, repository, _ = worker
    def fail(*args):
        raise PiOutputError(502, "Executor invalid structure")
    processor.pipeline = fail
    processor.process(MESSAGE)
    assert repository.failures[0][1] == 1
    assert redis.events[-1]["event"]["state"] == "FAILED"
    assert "格式" in redis.events[-1]["event"]["message"]


def test_worker_builds_context_persists_summary_completes_and_clears_active(worker):
    processor, redis, repository, published = worker
    processor.process(MESSAGE)
    assert repository.updates == [(8, __import__('app.analysis_status', fromlist=['result_to_markdown']).result_to_markdown(STATE['result']), '视频原始证据')]
    assert AnalysisCheckpoints(repository, redis).load_context(8)['userGoal'] == ''
    assert AnalysisCheckpoints(repository, redis).load_result(8, DIGEST)['result']['title'] == '视频摘要'
    assert redis.get(f"analysis:completed:{'a' * 32}:{DIGEST}") == '8'
    assert redis.get(f"analysis:active:media-8:{DIGEST}") is None
    assert redis.events[-1]['event']['state'] == 'COMPLETED'
    assert published == []
    assert any(event['event']['stage'] == 'AGENT_LOOP' for event in redis.events)


def test_completed_redelivery_does_not_run_model_or_context(worker):
    processor, redis, repository, _ = worker
    processor.process(MESSAGE)
    processor.pipeline = lambda *args: pytest.fail('completed task must not run model')
    processor.builder.build = lambda *args: pytest.fail('completed task must not rebuild context')
    processor.process(MESSAGE)
    assert len(repository.updates) == 2


def test_same_content_reuses_other_media_but_localizes_context(worker):
    processor, redis, repository, _ = worker
    processor.process(MESSAGE)
    repository.media[9] = {'id': 9, 'user_id': 4, 'file_path': 'http://minio/other.mp4'}
    processor.pipeline = lambda *args: pytest.fail('same-content result should be reused')
    processor.process({**MESSAGE, 'mediaId': 9})
    assert AnalysisCheckpoints(repository, redis).load_context(9)['source'] == 'http://minio/other.mp4'
    assert repository.updates[-1][0] == 9 and repository.updates[-1][2] is None


def test_transient_failure_retries_then_dead_letters_after_three_attempts(worker):
    processor, redis, repository, published = worker
    def fail(*args): raise RuntimeError('temporarily unavailable')
    processor.pipeline = fail
    for _ in range(2):
        with pytest.raises(RuntimeError): processor.process(MESSAGE)
        assert redis.events[-1]['event']['stage'] == 'RETRYING'
    processor.process(MESSAGE)
    assert len(published) == 1 and published[0]['mediaId'] == 8
    assert len(repository.failures) == 1
    assert redis.events[-1]['event']['stage'] == 'DEAD_LETTERED'
    assert redis.get(f'analysis:attempts:media-8:{DIGEST}') is None


def test_dead_letter_publish_failure_does_not_ack(worker):
    processor, _, repository, _ = worker
    processor.pipeline = lambda *args: (_ for _ in ()).throw(ValueError('bad source'))
    processor.publisher_factory = lambda: SimpleNamespace(publish=lambda _: (_ for _ in ()).throw(OSError('broker down')))
    with pytest.raises(OSError): processor.process(MESSAGE)


def test_budget_exhaustion_finishes_without_dead_letter(worker):
    from app.agent_budget import BudgetExceeded
    processor, redis, repository, published = worker
    processor.pipeline = lambda *args: (_ for _ in ()).throw(BudgetExceeded('budget'))
    processor.process(MESSAGE)
    assert published == [] and repository.failures == []
    assert redis.events[-1]['event']['stage'] == 'BUDGET_EXHAUSTED'
    assert redis.events[-1]['event']['message'] == '分析已达到本次任务的时间或用量限制，请稍后重试'


def test_revision_applies_once_and_does_not_reuse_old_result(worker):
    processor, redis, repository, _ = worker
    processor.process(MESSAGE)
    checkpoints = AnalysisCheckpoints(repository, redis)
    checkpoints.stage_revision(8, DIGEST, {'understoodGoal': '总结', 'tasks': ['按新要求总结']})
    called = []
    processor.pipeline = lambda *args: called.append(args) or copy.deepcopy(STATE)
    processor.process({**MESSAGE, 'action': 'REVISE_ANALYSIS'})
    assert len(called) == 1 and checkpoints.load_revision(8, DIGEST) is None
    assert checkpoints.load_plan(8, DIGEST)['tasks'] == ['按新要求总结']


@pytest.mark.parametrize('message', [None, {}, {**MESSAGE, 'action': 'DELETE'}, {**MESSAGE, 'userGoal': ''}])
def test_poison_message_records_and_dead_letters(worker, message):
    processor, _, repository, published = worker
    processor.process(message)
    assert repository.failures and published


def test_deleted_media_acknowledges_without_models(worker):
    processor, _, repository, published = worker
    repository.media.clear()
    processor.pipeline = lambda *args: pytest.fail('deleted media')
    processor.process(MESSAGE)
    assert published == []


def test_revision_redelivery_recovers_sql_result_after_cache_write_failure(worker):
    processor, redis, repository, published = worker
    AnalysisCheckpoints(repository, redis).stage_revision(8, DIGEST, None)
    original_set = redis.set
    failed = []
    def fail_once(key, value, **kwargs):
        if key.startswith('analysis:completed:') and not failed:
            failed.append(True)
            raise OSError('redis temporarily unavailable')
        return original_set(key, value, **kwargs)
    redis.set = fail_once
    with pytest.raises(OSError): processor.process({**MESSAGE, 'action': 'REVISE_ANALYSIS'})
    processor.pipeline = lambda *args: pytest.fail('SQL result already committed')
    processor.process({**MESSAGE, 'action': 'REVISE_ANALYSIS'})
    assert not published and redis.events[-1]['event']['state'] == 'COMPLETED'


def test_deletion_during_pipeline_purges_late_artifacts(worker):
    processor, redis, repository, _ = worker
    cleaned = []
    processor.cleanup = lambda media_id: cleaned.append(media_id)
    def pipeline(*args):
        repository.media.clear()
        return copy.deepcopy(STATE)
    processor.pipeline = pipeline
    processor.process(MESSAGE)
    assert cleaned == [8]
    assert not repository.updates


def test_context_lease_loss_never_persists_new_context(worker):
    processor, redis, repository, _ = worker
    class Lease:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def check(self): raise RuntimeError('lease lost')
    processor.lease_factory = lambda *args, **kwargs: Lease()
    with pytest.raises(RuntimeError):
        processor._context(8, 'http://minio/video.mp4', 'a' * 32, None)
    assert AnalysisCheckpoints(repository, redis).load_context(8) is None


def test_poison_message_with_task_identity_clears_active_after_dead_letter(worker):
    processor, redis, repository, published = worker
    redis.set(f'analysis:active:media-8:{DIGEST}', '8')
    redis.set(f'analysis:attempts:media-8:{DIGEST}', '1')
    processor.process({**MESSAGE, 'action': 'INVALID'})
    assert not redis.get(f'analysis:active:media-8:{DIGEST}')
    assert not redis.get(f'analysis:attempts:media-8:{DIGEST}')
    assert AnalysisCheckpoints(repository, redis).load_stage(8, DIGEST) == 'DEAD_LETTERED'


def test_worker_runs_actual_retrieval_and_agent_loop_with_injected_providers(worker, monkeypatch):
    monkeypatch.setenv("AGENT_RUNTIME", "python")
    from app import follow_up_models, qdrant
    processor, redis, repository, _ = worker
    long_context = copy.deepcopy(CONTEXT)
    long_context['segments'][0]['endMs'] = 360000
    processor.builder.build = lambda *args: long_context
    calls = []
    class Model:
        def __init__(self, trace): self.trace = trace
        def summarize(self, segments):
            return {'segmentSummary': '视频原始证据', 'keywords': ['视频']}
        def embed(self, text): return [1.0, 0.0]
        def plan(self, query): return {'semanticQuery': query, 'keywords': ['视频'], 'visualKeywords': []}
        def agent_plan(self, context, mode):
            calls.append('planner')
            return {'understoodGoal': context['userGoal'], 'tasks': ['核验视频原始证据']}
        def execute(self, context, plan, critique, mode):
            calls.append('executor')
            return copy.deepcopy(STATE['result'])
        def critique(self, context, plan, result, mode):
            calls.append('critic')
            return {'passed': True}
    class Vectors:
        def upsert(self, media_id, chunks): calls.append('qdrant')
        def search(self, *args): return [{'startMs': 0, 'endMs': 300000, 'score': 1.0}]
    monkeypatch.setattr(follow_up_models, 'FollowUpModel', Model)
    monkeypatch.setattr(qdrant, 'get_vector_store', lambda: Vectors)
    processor.pipeline = processor._pipeline
    processor.process(MESSAGE)
    state = AnalysisCheckpoints(repository, redis).load_result(8, DIGEST)
    assert state['critique']['passed'] and state['round'] == 1
    assert calls == ['qdrant', 'planner', 'executor', 'critic']
    assert repository.updates and redis.events[-1]['event']['state'] == 'COMPLETED'


def test_worker_uses_pi_harness_by_default_without_python_model(worker, monkeypatch):
    from app import pi_agent
    monkeypatch.delenv("AGENT_RUNTIME", raising=False)
    processor, redis, repository, _ = worker
    calls = []

    class Pi:
        def analyze(self, goal, media_id, user_id, ticket, mode, revised_plan):
            calls.append((goal, media_id, user_id, ticket, mode, revised_plan))
            return {**copy.deepcopy(STATE), "plan": {"understoodGoal": goal, "tasks": ["核验证据"]},
                    "toolCalls": 1}

    monkeypatch.setattr(pi_agent, "PiAgentClient", Pi)
    monkeypatch.setattr(pi_agent, "PiCapabilityService", lambda: SimpleNamespace(issue=lambda *_: "scoped"))
    processor.pipeline = processor._pipeline
    processor.process(MESSAGE)
    assert calls == [("总结", 8, 3, "scoped", "GENERAL", None)]
    assert AnalysisCheckpoints(repository, redis).load_plan(8, DIGEST)["tasks"] == ["核验证据"]
    assert redis.events[-1]["event"]["state"] == "COMPLETED"


def test_agent_progress_is_recoverable_when_pubsub_notification_fails(worker):
    from app.agent_loop import AgentLoop
    processor, redis, repository, _ = worker
    trace = SimpleNamespace(increment=lambda *args: None)
    loop = AgentLoop(repository, redis, None, None, trace, None, 8, 'GENERAL')
    loop.digest = DIGEST
    redis.publish = lambda *args: (_ for _ in ()).throw(OSError('pubsub unavailable'))
    loop._event('EXECUTOR_STARTED', '正在生成结果')
    redis.hashes.clear()  # A reconnect must also recover from the durable source.
    assert AnalysisCheckpoints(repository, redis).load_stage(8, DIGEST) == 'EXECUTOR_STARTED'
