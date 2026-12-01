import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app.database import get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store


GOAL = "梳理视频知识点"
DIGEST = hashlib.sha256(GOAL.encode()).hexdigest()
KEY = f"agent:checkpoint:8:goal:{DIGEST}"


@pytest.fixture
def plan_client():
    class Redis:
        def __init__(self):
            self.values = {}
            self.hashes = {}
            self.ttls = {}
            self.reads = []
            self.fail_read = False
            self.fail_write = False
            self.closed = False

        def get(self, key):
            return self.values.get(key)

        def set(self, key, value, ex=None):
            self.values[key] = value

        def hget(self, key, field):
            self.reads.append((key, field))
            if self.fail_read:
                raise RuntimeError("Redis unavailable")
            return self.hashes.get(key, {}).get(field)

        def hset(self, key, mapping):
            if self.fail_write:
                raise RuntimeError("Redis unavailable")
            self.hashes.setdefault(key, {}).update(mapping)

        def hdel(self, key, field):
            self.hashes.get(key, {}).pop(field, None)

        def expire(self, key, seconds):
            self.ttls[key] = seconds

        def close(self):
            self.closed = True

    class Repository:
        def __init__(self):
            self.row = {"id": 8, "user_id": 7, "file_path": "video.mp4"}
            self.payloads = {}
            self.reads = []
            self.closed = False

        def get_by_id(self, media_id):
            return self.row

        def get_checkpoint_payload(self, media_id, key):
            self.reads.append((media_id, key))
            return self.payloads.get(key)

        def close(self):
            self.closed = True

    redis, repository = Redis(), Repository()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), redis, repository, token
    finally:
        app.dependency_overrides.clear()


def plan(client, token, **params):
    return client.get("/analysis/agent-plan", params={"id": 8, "goal": GOAL, **params},
                      headers={"Authorization": f"Bearer {token}"})


def test_agent_plan_requires_login():
    response = TestClient(app).get("/analysis/agent-plan?id=8&goal=summary")
    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_agent_plan_reads_cached_plan_and_normalizes_understood_goal(plan_client):
    client, redis, repository, token = plan_client
    redis.hashes[KEY] = {"plan": json.dumps({
        "understoodGoal": "  理解概念并复习  ", "tasks": ["梳理概念", " 整理例题 "], "extra": "ignored",
    })}
    response = plan(client, token, goal="  " + GOAL + "  ")
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": {
        "understoodGoal": "理解概念并复习", "tasks": ["梳理概念", " 整理例题 "],
    }}
    assert redis.reads == [(KEY, "plan")]
    assert repository.reads == []
    assert repository.closed and redis.closed


def test_agent_plan_mysql_fallback_keeps_current_stage(plan_client):
    client, redis, repository, token = plan_client
    payload = json.dumps({"understoodGoal": "复习", "tasks": ["整理重点"]})
    repository.payloads[f"goal:{DIGEST}:plan"] = payload
    redis.hashes[KEY] = {"stage": "CRITIC_STARTED", "result": "existing-result"}
    response = plan(client, token)
    assert response.status_code == 200
    assert response.json()["data"] == {"understoodGoal": "复习", "tasks": ["整理重点"]}
    assert repository.reads == [(8, f"goal:{DIGEST}:plan")]
    assert redis.hashes[KEY] == {"stage": "CRITIC_STARTED", "result": "existing-result", "plan": payload}
    assert redis.ttls[KEY] == 7 * 24 * 60 * 60


def test_agent_plan_missing_plan_returns_null_success(plan_client):
    client, _, _, token = plan_client
    response = plan(client, token)
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": None}


@pytest.mark.parametrize("payload", ["{}", '{"understoodGoal":null,"tasks":null}'])
def test_agent_plan_applies_java_defaults(plan_client, payload):
    client, redis, _, token = plan_client
    redis.hashes[KEY] = {"plan": payload}
    assert plan(client, token).json()["data"] == {"understoodGoal": "", "tasks": []}


@pytest.mark.parametrize("bad_payload", ["bad-json", "[]", '{"tasks":[null]}', '{"tasks":"not-a-list"}'])
def test_agent_plan_invalid_cache_is_evicted_and_recovers_from_mysql(plan_client, bad_payload):
    client, redis, repository, token = plan_client
    redis.hashes[KEY] = {"plan": bad_payload}
    repository.payloads[f"goal:{DIGEST}:plan"] = '{"understoodGoal":"已恢复","tasks":["任务一"]}'
    response = plan(client, token)
    assert response.status_code == 200
    assert response.json()["data"] == {"understoodGoal": "已恢复", "tasks": ["任务一"]}
    assert redis.hashes[KEY]["plan"] == repository.payloads[f"goal:{DIGEST}:plan"]


def test_agent_plan_invalid_persisted_data_is_server_error(plan_client):
    client, _, repository, token = plan_client
    repository.payloads[f"goal:{DIGEST}:plan"] = "bad-json"
    response = plan(client, token)
    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert repository.closed


@pytest.mark.parametrize("failure", ["read", "write"])
def test_agent_plan_redis_failure_does_not_hide_persisted_plan(plan_client, failure):
    client, redis, repository, token = plan_client
    redis.fail_read = failure == "read"
    redis.fail_write = failure == "write"
    repository.payloads[f"goal:{DIGEST}:plan"] = '{"understoodGoal":"复习","tasks":[]}'
    response = plan(client, token)
    assert response.status_code == 200
    assert response.json()["data"] == {"understoodGoal": "复习", "tasks": []}


def test_agent_plan_separates_modes_using_java_digest(plan_client):
    client, redis, repository, token = plan_client
    digest = hashlib.sha256(("LEARNING␟" + GOAL).encode()).hexdigest()
    key = f"agent:checkpoint:8:goal:{digest}"
    redis.hashes[key] = {"plan": '{"understoodGoal":"学习","tasks":["自测"]}'}
    assert plan(client, token, mode=" learning ").json()["data"] == {
        "understoodGoal": "学习", "tasks": ["自测"],
    }
    assert plan(client, token).json()["data"] is None


@pytest.mark.parametrize(("row", "status"), [(None, 404), ({"user_id": 9, "file_path": "private"}, 403)])
def test_agent_plan_checks_owner_before_reading_checkpoint(plan_client, row, status):
    client, redis, repository, token = plan_client
    repository.row = row
    response = plan(client, token)
    assert response.status_code == status
    assert redis.reads == repository.reads == []


@pytest.mark.parametrize("params", [{"goal": " "}, {"goal": "x" * 501}, {"mode": "AUTO"}])
def test_agent_plan_rejects_invalid_goal_or_mode(plan_client, params):
    client, redis, repository, token = plan_client
    response = plan(client, token, **params)
    assert response.status_code == 400
    assert response.json()["code"] == 40000
    assert redis.reads == repository.reads == []


@pytest.mark.parametrize("params", [{"id": 8}, {"goal": GOAL}, {"id": "abc", "goal": GOAL}])
def test_agent_plan_rejects_missing_or_bad_query(plan_client, params):
    client, redis, repository, token = plan_client
    response = client.get("/analysis/agent-plan", params=params,
                          headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert redis.reads == repository.reads == []
