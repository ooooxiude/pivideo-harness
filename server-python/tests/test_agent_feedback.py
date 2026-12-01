import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.database import get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store


KEY = "agent:feedback:8"


@pytest.fixture
def feedback_client():
    class Redis:
        def __init__(self):
            self.values = {}
            self.lists = {}
            self.ttls = {}
            self.list_calls = []
            self.fail = False
            self.closed = False

        def get(self, key):
            return self.values.get(key)

        def set(self, key, value, ex=None):
            self.values[key] = value

        def rpush(self, key, value):
            if self.fail:
                raise RuntimeError("Redis unavailable")
            self.list_calls.append(("rpush", key))
            self.lists.setdefault(key, []).append(value)

        def ltrim(self, key, start, end):
            self.list_calls.append(("ltrim", key, start, end))
            assert (start, end) == (-200, -1)
            self.lists[key] = self.lists.get(key, [])[-200:]

        def expire(self, key, seconds):
            self.ttls[key] = seconds

        def lrange(self, key, start, end):
            if self.fail:
                raise RuntimeError("Redis unavailable")
            self.list_calls.append(("lrange", key, start, end))
            assert (start, end) == (0, -1)
            return self.lists.get(key, []).copy()

        def close(self):
            self.closed = True

    class Repository:
        def __init__(self):
            self.row = {"id": 8, "user_id": 7, "file_path": "video.mp4"}
            self.read_ids = []
            self.closed = False

        def get_by_id(self, media_id):
            self.read_ids.append(media_id)
            return self.row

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


def submit(client, token, **fields):
    return client.post("/analysis/agent-feedback", json={"mediaId": 8, "goal": "总结视频", **fields},
                       headers={"Authorization": f"Bearer {token}"})


def load(client, token, **params):
    return client.get("/analysis/agent-feedback", params={"id": 8, **params},
                      headers={"Authorization": f"Bearer {token}"})


@pytest.mark.parametrize("method", ["get", "post"])
def test_agent_feedback_requires_login(method):
    client = TestClient(app)
    response = (client.get("/analysis/agent-feedback?id=8") if method == "get" else
                client.post("/analysis/agent-feedback", json={"mediaId": 8, "goal": "summary"}))
    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_submit_feedback_preserves_java_normalization_and_redis_format(feedback_client):
    client, redis, repository, token = feedback_client
    response = submit(client, token, goal="  总结视频  ", mode=" learning ", rating=-1,
                      errorType=" 缺少证据 ", comment=" 需要补充来源 ", correctedGoal=" 核查观点 ",
                      correctedTasks=[None, " ", " 任务一 ", "任务二"], evidenceTimestamp=120000,
                      evidenceAccepted=False, createdAt="2026-10-28T10:20:30.123456789+08:00")
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": None}
    assert json.loads(redis.lists[KEY][0]) == {
        "mediaId": 8, "goal": "总结视频", "mode": "LEARNING", "rating": -1,
        "errorType": "缺少证据", "comment": "需要补充来源", "correctedGoal": "核查观点",
        "correctedTasks": ["任务一", "任务二"], "evidenceTimestamp": 120000,
        "evidenceAccepted": False, "createdAt": "2026-10-28T02:20:30.123456789Z",
    }
    assert redis.ttls[KEY] == 30 * 24 * 60 * 60
    assert ("ltrim", KEY, -200, -1) in redis.list_calls
    assert repository.closed and redis.closed


def test_submit_feedback_defaults_mode_tasks_and_timestamp(feedback_client):
    client, redis, _, token = feedback_client
    assert submit(client, token, rating=1).status_code == 200
    saved = json.loads(redis.lists[KEY][0])
    assert saved["mode"] == "GENERAL"
    assert saved["correctedTasks"] == []
    assert saved["comment"] is None
    assert saved["createdAt"].endswith("Z")
    assert datetime.fromisoformat(saved["createdAt"].replace("Z", "+00:00")).tzinfo is not None


def test_feedback_retains_latest_200_and_reads_in_insertion_order(feedback_client):
    client, redis, _, token = feedback_client
    redis.lists[KEY] = [json.dumps({"mediaId": 8, "goal": "old", "comment": str(i)}) for i in range(200)]
    assert submit(client, token, comment="latest").status_code == 200
    response = load(client, token)
    assert response.status_code == 200
    rows = response.json()["data"]
    assert len(rows) == 200
    assert rows[0]["comment"] == "1"
    assert rows[-1]["comment"] == "latest"


def test_feedback_get_skips_corrupt_records_and_preserves_legacy_fields(feedback_client):
    client, redis, _, token = feedback_client
    redis.lists[KEY] = ["bad-json", "null", '{"createdAt":"bad-date"}', json.dumps({
        "mediaId": 8, "goal": " old goal ", "rating": 2, "correctedTasks": None,
        "createdAt": "2026-10-28T01:00:00.123Z",
    })]
    response = load(client, token)
    assert response.status_code == 200
    assert response.json()["data"] == [{
        "mediaId": 8, "goal": " old goal ", "mode": None, "rating": 2,
        "errorType": None, "comment": None, "correctedGoal": None, "correctedTasks": None,
        "evidenceTimestamp": None, "evidenceAccepted": None, "createdAt": "2026-10-28T01:00:00.123Z",
    }]


def test_feedback_get_empty_list(feedback_client):
    client, _, _, token = feedback_client
    assert load(client, token).json() == {"code": 0, "message": "success", "data": []}


@pytest.mark.parametrize(("field", "value", "message"), [
    ("mediaId", None, "mediaId 不能为空"),
    ("goal", None, "分析目标不能为空"),
    ("goal", " ", "分析目标不能为空"),
    ("goal", "😀" * 251, "分析目标不能超过 500 字"),
    ("errorType", "x" * 65, "错误类型不能超过 64 字"),
    ("comment", "x" * 2001, "反馈说明不能超过 2000 字"),
    ("correctedGoal", "x" * 501, "修正后的分析目标不能超过 500 字"),
    ("correctedTasks", ["task"] * 6, "修正任务最多 5 条"),
    ("correctedTasks", ["x" * 501], "每条修正任务不能超过 500 字"),
    ("evidenceTimestamp", -1, "证据时间戳不能为负数"),
])
def test_feedback_rejects_java_validation_violations(feedback_client, field, value, message):
    client, redis, repository, token = feedback_client
    response = submit(client, token, **{field: value})
    assert response.status_code == 400
    assert response.json()["code"] == 40001
    assert message in response.json()["message"]
    if field == "correctedTasks" and len(value) == 1:
        assert "correctedTasks[0]" in response.json()["message"]
    assert repository.read_ids == []
    assert redis.list_calls == []


def test_feedback_rating_is_checked_before_media_lookup(feedback_client):
    client, redis, repository, token = feedback_client
    repository.row = None
    response = submit(client, token, rating=0)
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "rating 只能是 -1 或 1", "data": None}
    assert repository.read_ids == redis.list_calls == []


def test_feedback_bad_mode_is_rejected_after_owner_check(feedback_client):
    client, redis, repository, token = feedback_client
    response = submit(client, token, mode="AUTO")
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "不支持的分析模式: AUTO", "data": None}
    assert repository.read_ids == [8]
    assert redis.list_calls == []


@pytest.mark.parametrize(("row", "status"), [(None, 404), ({"user_id": 9, "file_path": "private"}, 403)])
@pytest.mark.parametrize("method", ["get", "post"])
def test_feedback_verifies_media_owner_before_redis(feedback_client, row, status, method):
    client, redis, repository, token = feedback_client
    repository.row = row
    response = load(client, token) if method == "get" else submit(client, token)
    assert response.status_code == status
    assert redis.list_calls == []
    assert repository.closed


@pytest.mark.parametrize("method", ["get", "post"])
def test_feedback_redis_failure_uses_server_error(feedback_client, method):
    client, redis, repository, token = feedback_client
    redis.fail = True
    response = load(client, token) if method == "get" else submit(client, token)
    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert repository.closed and redis.closed


def test_feedback_bad_created_at_is_unreadable_json_error(feedback_client):
    client, redis, _, token = feedback_client
    response = submit(client, token, createdAt="bad-date")
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert redis.list_calls == []


def test_feedback_get_missing_or_bad_id(feedback_client):
    client, redis, _, token = feedback_client
    for path in ("/analysis/agent-feedback", "/analysis/agent-feedback?id=abc"):
        response = client.get(path, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 400
        assert response.json()["code"] == 40000
    assert redis.list_calls == []


def test_feedback_post_missing_required_fields(feedback_client):
    client, redis, repository, token = feedback_client
    response = client.post("/analysis/agent-feedback", json={},
                           headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 400
    assert response.json()["code"] == 40001
    assert "mediaId 不能为空" in response.json()["message"]
    assert "分析目标不能为空" in response.json()["message"]
    assert repository.read_ids == redis.list_calls == []
