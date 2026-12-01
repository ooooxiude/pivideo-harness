import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app.database import MysqlMediaRepository, get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store


GOAL = "总结视频"
DIGEST = hashlib.sha256(GOAL.encode()).hexdigest()
KEY = f"agent:checkpoint:8:goal:{DIGEST}"
ACTIVE_KEY = f"analysis:active:media-8:{DIGEST}"


@pytest.fixture
def status_client():
    class Redis:
        def __init__(self):
            self.values = {}
            self.hashes = {}
            self.ttls = {}
            self.checkpoint_reads = []
            self.fail_cache = False
            self.fail_active = False
            self.closed = False

        def get(self, key):
            return self.values.get(key)

        def set(self, key, value, ex=None):
            self.values[key] = value

        def hget(self, key, field):
            self.checkpoint_reads.append((key, field))
            if self.fail_cache:
                raise RuntimeError("Redis cache unavailable")
            return self.hashes.get(key, {}).get(field)

        def hset(self, key, mapping):
            self.hashes.setdefault(key, {}).update(mapping)

        def hdel(self, key, field):
            self.hashes.get(key, {}).pop(field, None)

        def expire(self, key, seconds):
            self.ttls[key] = seconds

        def exists(self, key):
            if self.fail_active:
                raise RuntimeError("Redis unavailable")
            return int(key in self.values)

        def close(self):
            self.closed = True

    class Repository:
        def __init__(self):
            self.row = {"id": 8, "user_id": 7, "file_path": "video.mp4"}
            self.payloads = {}
            self.stages = {}
            self.reads = []
            self.closed = False

        def get_by_id(self, media_id):
            return self.row

        def get_checkpoint_payload(self, media_id, key):
            self.reads.append((media_id, key))
            return self.payloads.get(key)

        def get_checkpoint_stage(self, media_id, key):
            self.reads.append((media_id, key))
            return self.stages.get(key)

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


def status(client, token, **params):
    return client.get("/analysis/analysis-status", params={"id": 8, "goal": GOAL, **params},
                      headers={"Authorization": f"Bearer {token}"})


def save_result(redis, critique=None, key=KEY):
    redis.hashes.setdefault(key, {})["result"] = json.dumps({
        "goal": GOAL, "round": 1, "critique": critique,
        "result": {"title": " 视频报告 ", "conclusions": ["结论一"], "evidence": [
            {"timestampMs": 3661999, "source": " ASR+OCR ", "content": " 证据原文 ", "claim": "结论一"},
        ], "suggestions": ["建议一"], "sections": [
            {"key": "outline", "title": " 知识大纲 ", "items": ["知识点一"]},
        ]},
    })


MARKDOWN = (
    "## 视频报告\n\n## 核心结论\n- 结论一\n\n## 视频证据\n"
    "- [61:01] 语音与画面文字：证据原文\n\n## 建议\n- 建议一\n\n## 知识大纲\n- 知识点一\n"
)
WARNING = "分析已完成，但部分结论未通过 Critic 校验，请结合时间戳证据人工核验。"


@pytest.mark.parametrize(("source", "label"), [
    ("ASR", "语音内容"), ("OCR", "画面文字"), ("ASR+OCR", "语音与画面文字"),
    (None, "视频证据"), ("unexpected", "视频证据"),
])
def test_evidence_presentation_keeps_original_structured_evidence(source, label):
    from copy import deepcopy
    from app.analysis_status import result_to_markdown

    result = {"evidence": [{"timestampMs": 120000, "source": source, "content": "原始引文"}]}
    original = deepcopy(result)
    assert f"[02:00] {label}：原始引文" in result_to_markdown(result)
    assert result == original


def test_analysis_status_requires_login():
    response = TestClient(app).get("/analysis/analysis-status?id=8&goal=summary")
    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


@pytest.mark.parametrize("params", [{"goal": GOAL}, {"id": 8}, {"id": "abc", "goal": GOAL}])
def test_analysis_status_rejects_missing_or_bad_query(status_client, params):
    client, redis, repository, token = status_client
    response = client.get("/analysis/analysis-status", params=params,
                          headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert redis.checkpoint_reads == repository.reads == []


@pytest.mark.parametrize(("row", "expected"), [
    (None, 404), ({"id": 8, "user_id": 9, "file_path": "private.mp4"}, 403),
])
def test_analysis_status_checks_owner_before_checkpoints(status_client, row, expected):
    client, redis, repository, token = status_client
    repository.row = row
    response = status(client, token)
    assert response.status_code == expected
    assert redis.checkpoint_reads == repository.reads == []
    assert repository.closed


@pytest.mark.parametrize("params", [{"goal": " "}, {"goal": "x" * 501}, {"mode": "AUTO"}])
def test_analysis_status_rejects_invalid_goal_or_mode(status_client, params):
    client, redis, repository, token = status_client
    response = status(client, token, **params)
    assert response.status_code == 400
    assert response.json()["code"] == 40000
    assert redis.checkpoint_reads == repository.reads == []


def test_analysis_status_unsubmitted_task(status_client):
    client, redis, repository, token = status_client
    response = status(client, token)
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": {
        "state": "NOT_STARTED", "result": None, "message": "尚未提交分析任务",
    }}
    assert repository.closed and redis.closed


@pytest.mark.parametrize(("stage", "state", "message"), [
    (None, "QUEUED", "任务已排队"),
    ("QUEUED", "PROCESSING", "任务已排队"),
    ("CONSUMING", "PROCESSING", "正在分析视频"),
    ("VIDEO_CONTEXT", "PROCESSING", "正在解析视频语音和关键画面"),
    ("CONTEXT_COMPLETED", "PROCESSING", "正在解析视频语音和关键画面"),
    ("CHUNKS_COMPLETED", "PROCESSING", "正在检索与目标相关的视频证据"),
    ("PLAN_COMPLETED", "PROCESSING", "Planner 已完成任务拆解"),
    ("EXECUTOR_STARTED", "PROCESSING", "Executor 正在生成结构化产物"),
    ("EXECUTOR_COMPLETED", "PROCESSING", "Executor 正在生成结构化产物"),
    ("CRITIC_STARTED", "PROCESSING", "Critic 正在核验结论和证据"),
    ("CRITIC_RETRY_REQUIRED", "PROCESSING", "正在根据 Critic 反馈补充证据"),
    ("EVIDENCE_REFRESHED", "PROCESSING", "正在根据 Critic 反馈补充证据"),
    ("RETRYING", "PROCESSING", "任务执行异常，正在自动重试"),
])
def test_analysis_status_active_stage_messages(status_client, stage, state, message):
    client, redis, _, token = status_client
    redis.values[ACTIVE_KEY] = "8"
    if stage:
        redis.hashes[KEY] = {"stage": stage}
    response = status(client, token)
    assert response.status_code == 200
    assert response.json()["data"] == {"state": state, "result": None, "message": message}


@pytest.mark.parametrize(("stage", "message"), [
    ("BUDGET_EXHAUSTED", "分析已达到本次任务的时间或用量限制，请稍后重试"),
    ("FAILED", "分析失败，请稍后重试"),
    ("DEAD_LETTERED", "分析失败，请稍后重试"),
])
def test_analysis_status_terminal_failures_without_active_task(status_client, stage, message):
    client, redis, _, token = status_client
    redis.hashes[KEY] = {"stage": stage}
    assert status(client, token).json()["data"] == {"state": "FAILED", "result": None, "message": message}


def test_analysis_status_returns_java_markdown_and_mode_sections(status_client):
    client, redis, _, token = status_client
    save_result(redis, {"passed": True})
    response = status(client, token, goal="  " + GOAL + "  ")
    assert response.status_code == 200
    assert response.json()["data"] == {"state": "COMPLETED", "result": MARKDOWN, "message": "任务完成"}


@pytest.mark.parametrize("critique", [None, {"passed": False}])
def test_analysis_status_warns_when_critic_has_not_passed(status_client, critique):
    client, redis, _, token = status_client
    save_result(redis, critique)
    assert status(client, token).json()["data"] == {
        "state": "COMPLETED", "result": "> **结果提示：** " + WARNING + "\n\n" + MARKDOWN,
        "message": WARNING,
    }


def test_analysis_status_queued_revision_takes_precedence_over_old_result(status_client):
    client, redis, _, token = status_client
    save_result(redis, {"passed": True})
    redis.hashes[KEY + ":revision"] = {"revision": json.dumps({"plan": None, "applied": False})}
    redis.values[ACTIVE_KEY] = "8"
    assert status(client, token).json()["data"] == {
        "state": "QUEUED", "result": None, "message": "修订任务已排队，等待按新计划执行",
    }
    del redis.values[ACTIVE_KEY]
    assert status(client, token).json()["data"]["state"] == "COMPLETED"


def test_analysis_status_modes_use_separate_checkpoint_keys(status_client):
    client, redis, _, token = status_client
    learning_digest = hashlib.sha256(("LEARNING␟" + GOAL).encode()).hexdigest()
    learning_key = f"agent:checkpoint:8:goal:{learning_digest}"
    save_result(redis, {"passed": True}, key=learning_key)
    assert status(client, token, mode=" learning ").json()["data"]["state"] == "COMPLETED"
    assert status(client, token).json()["data"]["state"] == "NOT_STARTED"


def test_analysis_status_bad_cache_uses_mysql_result_preserving_stage(status_client):
    client, redis, repository, token = status_client
    save_result(redis, {"passed": True})
    repository.payloads[f"goal:{DIGEST}:result"] = redis.hashes[KEY]["result"]
    redis.hashes[KEY] = {"result": "bad-json", "stage": "COMPLETED"}
    response = status(client, token)
    assert response.status_code == 200
    assert response.json()["data"]["result"] == MARKDOWN
    assert redis.hashes[KEY]["stage"] == "COMPLETED"
    assert redis.ttls[KEY] == 7 * 24 * 60 * 60


def test_analysis_status_invalid_cached_evidence_uses_valid_mysql_result(status_client):
    client, redis, repository, token = status_client
    save_result(redis, {"passed": True})
    repository.payloads[f"goal:{DIGEST}:result"] = redis.hashes[KEY]["result"]
    bad_result = json.loads(redis.hashes[KEY]["result"])
    bad_result["result"]["evidence"][0]["timestampMs"] = -1
    redis.hashes[KEY]["result"] = json.dumps(bad_result)

    response = status(client, token)

    assert response.status_code == 200
    assert response.json()["data"]["result"] == MARKDOWN


def test_analysis_status_missing_result_fields_use_java_defaults(status_client):
    client, redis, _, token = status_client
    redis.hashes[KEY] = {"result": json.dumps({
        "goal": GOAL, "round": 0, "result": {}, "critique": {"passed": True},
    })}

    response = status(client, token)

    assert response.json()["data"]["result"] == "## 未命名分析\n\n## 核心结论\n\n## 视频证据\n\n## 建议\n"


def test_analysis_status_unknown_cached_stage_uses_mysql(status_client):
    client, redis, repository, token = status_client
    redis.hashes[KEY] = {"stage": "unknown"}
    redis.values[ACTIVE_KEY] = "8"
    repository.stages[f"goal:{DIGEST}:stage"] = "CRITIC_STARTED"
    response = status(client, token)
    assert response.json()["data"]["message"] == "Critic 正在核验结论和证据"
    assert redis.hashes[KEY]["stage"] == "CRITIC_STARTED"


def test_analysis_status_mysql_revision_marker_also_overrides_old_result(status_client):
    client, redis, repository, token = status_client
    save_result(redis, {"passed": True})
    repository.payloads[f"revision:{DIGEST}"] = json.dumps({"applied": False})
    redis.values[ACTIVE_KEY] = "8"
    assert status(client, token).json()["data"]["state"] == "QUEUED"
    assert (8, f"revision:{DIGEST}") in repository.reads


def test_analysis_status_corrupt_persisted_checkpoint_is_server_error(status_client):
    client, _, repository, token = status_client
    repository.payloads[f"goal:{DIGEST}:result"] = "bad-json"
    response = status(client, token)
    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}


def test_analysis_status_cache_failure_can_recover_result_from_mysql(status_client):
    client, redis, repository, token = status_client
    save_result(redis, {"passed": True})
    repository.payloads[f"goal:{DIGEST}:result"] = redis.hashes[KEY]["result"]
    redis.fail_cache = True
    response = status(client, token)
    assert response.status_code == 200
    assert response.json()["data"]["state"] == "COMPLETED"


def test_checkpoint_stage_query_is_parameterized():
    class Cursor:
        def execute(self, query, parameters):
            self.query = query
            self.parameters = parameters

        def fetchone(self):
            return ("PLAN_COMPLETED",)

        def close(self):
            self.closed = True

    class Connection:
        def __init__(self):
            self.result = Cursor()

        def cursor(self):
            return self.result

    repository = object.__new__(MysqlMediaRepository)
    repository.connection = Connection()
    assert repository.get_checkpoint_stage(8, "goal:abc:stage") == "PLAN_COMPLETED"
    cursor = repository.connection.result
    assert cursor.parameters == (8, "goal:abc:stage")
    assert "SELECT stage FROM agent_checkpoints WHERE media_id = %s AND checkpoint_key = %s" == cursor.query
    assert cursor.closed
