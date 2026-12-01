import json

import pytest
from fastapi.testclient import TestClient

from app.analysis_submit import goal_digest
from app.database import MysqlMediaRepository, get_media_repository
from app.main import app
from app.rocketmq import get_analysis_publisher
from app.session import RedisSessionStore, get_session_store


GOAL = "总结视频"
REVISED_GOAL = "核查观点"


@pytest.fixture
def revision_client():
    class Redis:
        def __init__(self):
            self.values, self.hashes, self.lists, self.sets, self.ttls = {}, {}, {}, {}, {}
            self.events = []
            self.allowed, self.quota_fail, self.event_fail = True, False, False
            self.cache_fail, self.feedback_fail = False, False
            self.closed = False

        def get(self, key):
            return self.values.get(key)

        def exists(self, key):
            return int(key in self.values)

        def hget(self, key, field):
            return self.hashes.get(key, {}).get(field)

        def set(self, key, value, ex=None, nx=False):
            if nx and key in self.values:
                return False
            self.values[key], self.ttls[key] = value, ex
            return True

        def delete(self, key):
            self.values.pop(key, None)
            self.hashes.pop(key, None)

        def hset(self, key, mapping):
            self.hashes.setdefault(key, {}).update(mapping)
            if self.cache_fail:
                raise RuntimeError("partial cache write")

        def hdel(self, key, field):
            self.hashes.get(key, {}).pop(field, None)

        def expire(self, key, seconds):
            self.ttls[key] = seconds

        def sadd(self, key, member):
            self.sets.setdefault(key, set()).add(member)

        def rpush(self, key, value):
            if self.feedback_fail:
                raise RuntimeError("feedback unavailable")
            self.lists.setdefault(key, []).append(value)

        def ltrim(self, key, start, end):
            assert (start, end) == (-200, -1)
            self.lists[key] = self.lists[key][-200:]

        def eval(self, script, count, *args):
            if self.quota_fail:
                raise RuntimeError("quota unavailable")
            return int(self.allowed)

        def publish(self, channel, payload):
            if self.event_fail:
                raise RuntimeError("pubsub unavailable")
            self.events.append((channel, json.loads(payload)))

        def close(self):
            self.closed = True

    class Repository:
        def __init__(self):
            self.row = {"id": 8, "user_id": 7, "file_path": "video.mp4", "content_hash": "a" * 32}
            self.payloads, self.stages, self.read_ids, self.deletions = {}, {}, [], []
            self.fail = False
            self.closed = False

        def get_by_id(self, media_id):
            self.read_ids.append(media_id)
            return self.row

        def get_checkpoint_payload(self, media_id, key):
            return self.payloads.get(key)

        def get_checkpoint_stage(self, media_id, key):
            return self.stages.get(key)

        def upsert_checkpoint(self, media_id, key, stage, payload):
            if self.fail:
                raise RuntimeError("checkpoint unavailable")
            self.payloads[key], self.stages[key] = payload, stage

        def delete_checkpoint(self, media_id, key):
            self.deletions.append((media_id, key))
            self.payloads.pop(key, None)
            self.stages.pop(key, None)

        def close(self):
            self.closed = True

    class Publisher:
        def __init__(self):
            self.messages = []
            self.fail = False

        def publish(self, message):
            # The Java consumer must be able to read the committed revision immediately.
            key = "revision:" + goal_digest(message["userGoal"], message["mode"])
            assert key in repository.payloads
            if self.fail:
                raise RuntimeError("broker unavailable")
            self.messages.append(message)

    redis, repository, publisher = Redis(), Repository(), Publisher()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    app.dependency_overrides[get_analysis_publisher] = lambda: lambda: publisher
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), redis, repository, publisher, token
    finally:
        app.dependency_overrides.clear()


def revise(context, params=None, **fields):
    client, _, _, _, token = context
    return client.post("/analysis/agent-revise", params=params,
                       json={"mediaId": 8, "goal": GOAL, **fields},
                       headers={"Authorization": f"Bearer {token}"})


def keys(goal=GOAL, mode="GENERAL"):
    digest = goal_digest(goal, mode)
    return (f"analysis:active:media-8:{digest}", f"revision:{digest}",
            f"agent:checkpoint:8:goal:{digest}:revision")


def test_revision_requires_login():
    response = TestClient(app).post("/analysis/agent-revise", json={"mediaId": 8, "goal": GOAL})
    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_revision_stages_java_checkpoint_and_feedback_before_mq(revision_client):
    _, redis, repository, publisher, _ = revision_client
    response = revise(revision_client, goal="  总结视频  ", mode=" review ", correctedGoal=" 核查观点 ",
                      correctedTasks=[None, " ", " 核查来源 ", "核查时间"], rating=-1,
                      createdAt="2026-10-28T10:20:30.123456789+08:00")
    assert response.status_code == 202
    assert response.json() == {"code": 0, "message": "success", "data": None}
    active, checkpoint, cache = keys(REVISED_GOAL, "REVIEW")
    marker = {"plan": {"understoodGoal": REVISED_GOAL, "tasks": ["核查来源", "核查时间"]}, "applied": False}
    assert json.loads(repository.payloads[checkpoint]) == marker
    assert repository.stages[checkpoint] == "REVISION_PENDING"
    assert json.loads(redis.hashes[cache]["revision"]) == marker
    assert redis.hashes[cache]["stage"] == "REVISION_PENDING"
    assert redis.sets["agent:checkpoint:8:goals"] == {cache}
    assert redis.ttls[cache] == redis.ttls["agent:checkpoint:8:goals"] == 7 * 86400
    assert redis.values[active] == "8" and redis.ttls[active] == 6 * 3600
    saved = json.loads(redis.lists["agent:feedback:8"][0])
    assert saved["goal"] == GOAL and saved["mode"] == "REVIEW"
    assert saved["correctedTasks"] == ["核查来源", "核查时间"]
    assert saved["createdAt"] == "2026-10-28T02:20:30.123456789Z"
    assert redis.ttls["agent:feedback:8"] == 30 * 86400
    assert publisher.messages == [{"mediaId": 8, "action": "REVISE_ANALYSIS", "contentHash": "media-8",
                                  "userGoal": REVISED_GOAL, "mode": "REVIEW"}]
    assert redis.events == [("dovideo:task-events", {
        "key": "analysis:8:" + goal_digest(REVISED_GOAL, "REVIEW"),
        "event": {"state": "QUEUED", "result": None, "message": "任务已进入异步分析队列", "stage": "QUEUED"},
    })]
    assert repository.closed and redis.closed


@pytest.mark.parametrize(("query", "body_mode", "expected"), [
    (None, None, "GENERAL"), (None, " learning ", "LEARNING"),
    ({"mode": "  "}, "review", "REVIEW"), ({"mode": "creation"}, "invalid", "CREATION"),
])
def test_revision_mode_override_and_empty_plan(revision_client, query, body_mode, expected):
    _, redis, repository, publisher, _ = revision_client
    assert revise(revision_client, params=query, mode=body_mode, correctedGoal=" ",
                  correctedTasks=[None, " "]).status_code == 202
    assert publisher.messages[0]["mode"] == expected
    assert publisher.messages[0]["userGoal"] == GOAL
    assert json.loads(repository.payloads[keys(mode=expected)[1]]) == {"plan": None, "applied": False}


@pytest.mark.parametrize("send_failure", [False, True])
def test_revision_preserves_old_result_until_worker_starts(revision_client, send_failure):
    _, redis, repository, publisher, _ = revision_client
    digest = goal_digest(GOAL, "GENERAL")
    old_key = f"goal:{digest}:result"
    cache_key = f"agent:checkpoint:8:goal:{digest}"
    repository.payloads[old_key] = "old result"
    redis.hashes[cache_key] = {"result": "old result", "stage": "COMPLETED"}
    publisher.fail = send_failure
    response = revise(revision_client)
    assert response.status_code == (500 if send_failure else 202)
    assert repository.payloads[old_key] == "old result"
    assert redis.hashes[cache_key] == {"result": "old result", "stage": "COMPLETED"}
    if send_failure:
        assert response.json() == {"code": 50000, "message": "任务提交失败", "data": None}
        active, checkpoint, cache = keys()
        assert active not in redis.values and checkpoint not in repository.payloads
        assert cache not in redis.hashes
        assert repository.deletions == [(8, checkpoint)]
        # Java retains the feedback even when dispatch fails.
        assert len(redis.lists["agent:feedback:8"]) == 1


@pytest.mark.parametrize(("failure", "status", "message"), [
    ("duplicate", 409, "相同视频和分析目标正在处理中"),
    ("quota", 429, "系统繁忙，请稍后再试"), ("quota_error", 500, "任务提交失败"),
])
def test_rejected_revision_does_not_stage_or_save_feedback(revision_client, failure, status, message):
    _, redis, repository, publisher, _ = revision_client
    active, checkpoint, cache = keys()
    if failure == "duplicate":
        redis.values[active] = "existing"
    redis.allowed = failure != "quota"
    redis.quota_fail = failure == "quota_error"
    response = revise(revision_client)
    assert response.status_code == status
    assert response.json() == {"code": status * 100, "message": message, "data": None}
    assert repository.payloads == {} and redis.lists == {} and publisher.messages == []
    assert (active in redis.values) == (failure == "duplicate")
    if failure == "duplicate":
        assert redis.values[active] == "existing"


@pytest.mark.parametrize("failure", ["database", "feedback"])
def test_staging_failure_releases_active_without_publishing(revision_client, failure):
    _, redis, repository, publisher, _ = revision_client
    repository.fail = failure == "database"
    redis.feedback_fail = failure == "feedback"
    response = revise(revision_client)
    assert response.status_code == 500 and response.json()["message"] == "任务提交失败"
    active, checkpoint, cache = keys()
    assert active not in redis.values and checkpoint not in repository.payloads and cache not in redis.hashes
    assert publisher.messages == []


@pytest.mark.parametrize("cache_missing", [False, True])
def test_status_reads_pending_revision_from_shared_cache_or_database(revision_client, cache_missing):
    client, redis, repository, _, token = revision_client
    digest = goal_digest(GOAL, "GENERAL")
    old_result = json.dumps({"goal": GOAL, "round": 1, "result": {"title": "原报告"},
                             "critique": {"passed": True}})
    repository.payloads[f"goal:{digest}:result"] = old_result
    assert revise(revision_client).status_code == 202
    if cache_missing:
        redis.hashes.clear()
    response = client.get("/analysis/analysis-status", params={"id": 8, "goal": GOAL},
                          headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["data"] == {"state": "QUEUED", "result": None,
                                       "message": "修订任务已排队，等待按新计划执行"}
    assert repository.payloads[f"goal:{digest}:result"] == old_result


@pytest.mark.parametrize("failure", ["cache", "event", "index"])
def test_best_effort_cache_and_notifications_do_not_reject_accepted_revision(revision_client, failure):
    _, redis, repository, publisher, _ = revision_client
    redis.cache_fail, redis.event_fail = failure == "cache", failure == "event"
    if failure == "index":
        def fail_index(*args):
            raise RuntimeError("index unavailable")
        redis.sadd = fail_index
    assert revise(revision_client).status_code == 202
    active, checkpoint, cache = keys()
    assert active in redis.values and checkpoint in repository.payloads and len(publisher.messages) == 1
    if failure == "cache":
        assert redis.hashes[cache] == {}


@pytest.mark.parametrize(("fields", "status", "message"), [
    ({"rating": 0}, 400, "rating 只能是 -1 或 1"),
    ({"mode": "bad"}, 400, "不支持的分析模式: bad"),
    ({"goal": " "}, 400, "不能为空"), ({"correctedGoal": "x" * 501}, 400, "500"),
    ({"correctedTasks": ["a"] * 6}, 400, "最多 5 条"),
    ({"evidenceTimestamp": -1}, 400, "不能为负数"),
])
def test_revision_reuses_feedback_validation(revision_client, fields, status, message):
    _, redis, repository, publisher, _ = revision_client
    response = revise(revision_client, **fields)
    assert response.status_code == status
    assert message in response.json()["message"]
    assert repository.payloads == {} and redis.lists == {} and publisher.messages == []


@pytest.mark.parametrize("owner", [None, 9])
def test_revision_checks_media_ownership_before_mode(revision_client, owner):
    _, redis, repository, publisher, _ = revision_client
    repository.row = None if owner is None else {**repository.row, "user_id": owner}
    response = revise(revision_client, mode="bad")
    assert response.status_code == (404 if owner is None else 403)
    assert repository.closed and repository.payloads == {} and redis.lists == {} and publisher.messages == []


@pytest.mark.parametrize("operation", ["upsert", "delete"])
@pytest.mark.parametrize("fail", [False, True])
def test_checkpoint_writes_are_parameterized_and_transactional(operation, fail):
    class Cursor:
        def execute(self, sql, params):
            self.sql, self.params = sql, params
            if fail:
                raise RuntimeError("database failed")

        def close(self):
            self.closed = True

    class Connection:
        def __init__(self):
            self.cur = Cursor()
            self.committed = self.rolled_back = False

        def cursor(self):
            return self.cur

        def commit(self):
            self.committed = True

        def rollback(self):
            self.rolled_back = True

    repository = object.__new__(MysqlMediaRepository)
    repository.connection = connection = Connection()

    def write():
        if operation == "upsert":
            repository.upsert_checkpoint(8, "revision:abc", "REVISION_PENDING", '{"plan":null,"applied":false}')
        else:
            repository.delete_checkpoint(8, "revision:abc")

    if fail:
        with pytest.raises(RuntimeError, match="database failed"):
            write()
    else:
        write()
    assert connection.committed == (not fail) and connection.rolled_back == fail
    assert connection.cur.closed
    if operation == "upsert":
        assert "ON DUPLICATE KEY UPDATE" in connection.cur.sql
        assert connection.cur.params == (8, "revision:abc", "REVISION_PENDING", '{"plan":null,"applied":false}')
    else:
        assert "checkpoint_key = %s" in connection.cur.sql
        assert connection.cur.params == (8, "revision:abc")
