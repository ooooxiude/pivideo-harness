import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app.database import get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store


GOAL = "检查视频观点"
DEFAULT_GOAL = "理解视频核心内容并生成结构化分析报告"


def digest(goal=GOAL, mode="GENERAL"):
    value = goal if mode == "GENERAL" else mode + "␟" + goal
    return hashlib.sha256(value.encode()).hexdigest()


def test_analysis_submit_requires_login():
    response = TestClient(app).post("/analysis/ai?id=8")
    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


@pytest.fixture
def submit_client():
    from app.rocketmq import get_analysis_publisher

    class Redis:
        def __init__(self):
            self.values = {}
            self.hashes = {}
            self.ttls = {}
            self.events = []
            self.quota_allowed = True
            self.quota_fail = False
            self.event_fail = False
            self.closed = False

        def get(self, key):
            return self.values.get(key)

        def set(self, key, value, ex=None, nx=False):
            if nx and key in self.values:
                return False
            self.values[key] = value
            self.ttls[key] = ex
            return True

        def delete(self, key):
            self.values.pop(key, None)

        def hget(self, key, field):
            return self.hashes.get(key, {}).get(field)

        def hset(self, key, mapping):
            self.hashes.setdefault(key, {}).update(mapping)

        def hdel(self, key, field):
            self.hashes.get(key, {}).pop(field, None)

        def expire(self, key, seconds):
            self.ttls[key] = seconds

        def eval(self, script, count, *args):
            if self.quota_fail:
                raise RuntimeError("Redis quota unavailable")
            return int(self.quota_allowed)

        def publish(self, channel, payload):
            if self.event_fail:
                raise RuntimeError("pubsub unavailable")
            self.events.append((channel, json.loads(payload)))

        def close(self):
            self.closed = True

    class Repository:
        def __init__(self):
            self.row = {"id": 8, "user_id": 7, "file_path": "http://minio/media/video.mp4",
                        "content_hash": "A" * 32}
            self.payload = None
            self.checkpoint_reads = []
            self.closed = False

        def get_by_id(self, media_id):
            return self.row

        def get_checkpoint_payload(self, media_id, key):
            self.checkpoint_reads.append((media_id, key))
            return self.payload

        def close(self):
            self.closed = True

    class Publisher:
        def __init__(self):
            self.messages = []
            self.fail = False

        def publish(self, message):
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


def submit(client, token, **params):
    return client.post("/analysis/ai", params={"id": 8, "goal": GOAL, **params},
                       headers={"Authorization": f"Bearer {token}"})


def test_analysis_submit_publishes_java_message_and_queued_event(submit_client):
    client, redis, repository, publisher, token = submit_client

    response = submit(client, token, goal="  " + GOAL + "  ", mode=" review ")

    assert response.status_code == 202
    assert response.json() == {"code": 0, "message": "success", "data": None}
    assert publisher.messages == [{"mediaId": 8, "action": "START_ANALYSIS",
        "contentHash": "a" * 32, "userGoal": GOAL, "mode": "REVIEW"}]
    active = f"analysis:active:media-8:{digest(mode='REVIEW')}"
    assert redis.values[active] == "8"
    assert redis.ttls[active] == 6 * 60 * 60
    assert redis.events == [("dovideo:task-events", {
        "key": f"analysis:8:{digest(mode='REVIEW')}", "event": {
            "state": "QUEUED", "result": None, "message": "任务已进入异步分析队列", "stage": "QUEUED",
        },
    })]
    assert repository.closed and redis.closed


def test_analysis_submit_defaults_goal_and_mode(submit_client):
    client, redis, _, publisher, token = submit_client
    response = client.post("/analysis/ai?id=8", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 202
    assert publisher.messages[0]["userGoal"] == DEFAULT_GOAL
    assert publisher.messages[0]["mode"] == "GENERAL"
    assert f"analysis:active:media-8:{digest(DEFAULT_GOAL)}" in redis.values


def test_analysis_submit_form_parameters(submit_client):
    client, _, _, publisher, token = submit_client
    response = client.post("/analysis/ai", data={"id": "8", "goal": GOAL, "mode": "LEARNING"},
                           headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 202
    assert publisher.messages[0]["mode"] == "LEARNING"


@pytest.mark.parametrize(("params", "message"), [
    ({"goal": " "}, "分析目标不能为空且不能超过 500 字"),
    ({"goal": "x" * 501}, "分析目标不能为空且不能超过 500 字"),
    ({"mode": "AUTO"}, "不支持的分析模式: AUTO"),
    ({"id": "abc"}, "请求参数不合法"),
])
def test_analysis_submit_rejects_bad_parameters_before_dispatch(submit_client, params, message):
    client, redis, _, publisher, token = submit_client
    response = submit(client, token, **params)
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": message, "data": None}
    assert publisher.messages == []
    assert not any(key.startswith("analysis:active:") for key in redis.values)


@pytest.mark.parametrize(("row", "status", "message"), [
    (None, 404, "文件不存在"),
    ({"id": 8, "user_id": 9, "file_path": "private.mp4"}, 403, "无权访问该文件"),
])
def test_analysis_submit_checks_media_ownership(submit_client, row, status, message):
    client, _, repository, publisher, token = submit_client
    repository.row = row
    response = submit(client, token)
    assert response.status_code == status
    assert response.json()["message"] == message
    assert publisher.messages == []
    assert repository.checkpoint_reads == []


def test_analysis_submit_cached_result_returns_200_without_new_task(submit_client):
    client, redis, _, publisher, token = submit_client
    key = f"agent:checkpoint:8:goal:{digest()}"
    redis.hashes[key] = {"result": json.dumps({"goal": GOAL, "round": 1, "result": {}})}
    response = submit(client, token)
    assert response.status_code == 200
    assert publisher.messages == []
    assert redis.events == []


def test_analysis_submit_corrupt_cache_uses_persisted_result_without_rewinding_stage(submit_client):
    client, redis, repository, publisher, token = submit_client
    key = f"agent:checkpoint:8:goal:{digest()}"
    redis.hashes[key] = {"result": "broken", "stage": "COMPLETED"}
    repository.payload = json.dumps({"goal": GOAL, "round": 1})
    response = submit(client, token)
    assert response.status_code == 200
    assert repository.checkpoint_reads == [(8, f"goal:{digest()}:result")]
    assert redis.hashes[key]["stage"] == "COMPLETED"
    assert redis.hashes[key]["result"] == repository.payload
    assert publisher.messages == []


def test_analysis_submit_duplicate_returns_conflict(submit_client):
    client, _, _, publisher, token = submit_client
    assert submit(client, token).status_code == 202
    response = submit(client, token)
    assert response.status_code == 409
    assert response.json() == {"code": 40900, "message": "相同视频和分析目标正在处理中", "data": None}
    assert len(publisher.messages) == 1


def test_analysis_submit_modes_have_distinct_task_identity(submit_client):
    client, _, _, publisher, token = submit_client
    assert submit(client, token).status_code == 202
    assert submit(client, token, mode="REVIEW").status_code == 202
    assert len(publisher.messages) == 2


@pytest.mark.parametrize(("failure", "status", "message"), [
    ("quota", 429, "系统繁忙，请稍后再试"),
    ("quota_error", 500, "任务提交失败"),
    ("broker", 500, "任务提交失败"),
])
def test_analysis_submit_failed_dispatch_releases_active_key(submit_client, failure, status, message):
    client, redis, _, publisher, token = submit_client
    redis.quota_allowed = failure != "quota"
    redis.quota_fail = failure == "quota_error"
    publisher.fail = failure == "broker"
    response = submit(client, token)
    assert response.status_code == status
    assert response.json() == {"code": status * 100, "message": message, "data": None}
    assert not any(key.startswith("analysis:active:") for key in redis.values)
    assert redis.events == []


def test_analysis_submit_notification_failure_still_returns_accepted(submit_client):
    client, redis, _, publisher, token = submit_client
    redis.event_fail = True
    response = submit(client, token)
    assert response.status_code == 202
    assert len(publisher.messages) == 1


def test_analysis_submit_invalid_content_hash_uses_media_scope(submit_client):
    client, redis, repository, publisher, token = submit_client
    repository.row["content_hash"] = "invalid"
    response = submit(client, token)
    assert response.status_code == 202
    assert publisher.messages[0]["contentHash"] == "media-8"
