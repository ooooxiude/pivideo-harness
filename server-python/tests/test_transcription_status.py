import copy
import json

import pytest
from fastapi.testclient import TestClient

from app.database import MysqlMediaRepository, get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store
from app.task_events import get_task_event_source


ACTIVE = "transcription:active:8"
STATE = "transcription:state:8"
EVENT_KEY = "transcription:8:default"
ENDPOINTS = ["transcription-status", "transcription-events"]


def notification(state="COMPLETED", key=EVENT_KEY, **fields):
    return json.dumps({"key": key, "event": {
        "state": state, "result": "转写文本\n第二行" if state == "COMPLETED" else None,
        "message": "任务完成" if state == "COMPLETED" else "正在识别视频语音",
        "stage": "COMPLETED" if state == "COMPLETED" else "ASR", **fields,
    }})


@pytest.fixture
def transcription_client():
    class Source:
        def __init__(self):
            self.pending, self.live = [], [notification()]
            self.subscribed = self.closed = self.fail_subscribe = False
            self.on_subscribe = None

        async def subscribe(self):
            self.subscribed = True
            if self.fail_subscribe:
                raise RuntimeError("subscription unavailable")
            if self.on_subscribe:
                self.on_subscribe()

        async def get_message(self, timeout):
            messages = self.pending if timeout == 0 else self.live
            if messages:
                return messages.pop(0)
            if timeout == 0:
                return None
            raise RuntimeError("pubsub disconnected")

        async def close(self):
            self.closed = True

    class Redis:
        def __init__(self):
            self.values = {}
            self.reads = []
            self.fail_state = self.fail_active = False
            self.closes = 0

        def get(self, key):
            if key == STATE:
                self.reads.append(("get", key))
                if self.fail_state:
                    raise RuntimeError("runtime state unavailable")
            return self.values.get(key)

        def set(self, key, value, ex=None):
            self.values[key] = value

        def exists(self, key):
            self.reads.append(("exists", key))
            if self.fail_active:
                raise RuntimeError("active flag unavailable")
            return int(key in self.values)

        def close(self):
            self.closes += 1

    class Database:
        def __init__(self):
            self.row = {"id": 8, "user_id": 7, "file_path": "video.mp4", "transcript_text": None}
            self.connections = []
            self.require_subscription = False
            self.during_snapshot = None
            self.fail_snapshot = False

        def connect(self):
            # Model a repeatable-read transaction: each connection keeps its first snapshot.
            db = self

            class Repository:
                def __init__(self):
                    self.row = copy.deepcopy(db.row)
                    self.closed, self.reads = False, []

                def get_by_id(self, media_id):
                    self.reads.append(("owner", media_id))
                    return self.row

                def get_transcription_by_id(self, media_id):
                    if db.require_subscription:
                        assert source.subscribed, "transcript snapshot read before subscription registration"
                    self.reads.append(("transcript", media_id))
                    if db.fail_snapshot:
                        raise RuntimeError("transcript lookup failed")
                    if db.during_snapshot:
                        action, db.during_snapshot = db.during_snapshot, None
                        action()
                    return self.row

                def close(self):
                    self.closed = True

            repository = Repository()
            self.connections.append(repository)
            return repository

    redis, source, db = Redis(), Source(), Database()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: db.connect
    app.dependency_overrides[get_task_event_source] = lambda: lambda: source
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), redis, db, source, token
    finally:
        app.dependency_overrides.clear()


def query(context, endpoint="transcription-status", **params):
    client, _, _, _, token = context
    return client.get(f"/analysis/{endpoint}", params={"id": 8, **params},
                      headers={"Authorization": f"Bearer {token}"})


def frames(response):
    return [json.loads(frame.split("data: ", 1)[1]) for frame in response.text.split("\n\n")
            if frame.startswith("event: task-status\n")]


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_transcription_queries_require_login(endpoint):
    response = TestClient(app).get(f"/analysis/{endpoint}?id=8")
    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("row,status", [(None, 404), ({"id": 8, "user_id": 9, "file_path": "private"}, 403)])
def test_transcription_queries_check_owner_before_redis_or_subscribing(transcription_client, endpoint, row, status):
    _, redis, db, source, _ = transcription_client
    db.row = row
    response = query(transcription_client, endpoint)
    assert response.status_code == status
    assert not source.subscribed and redis.reads == []
    assert all(connection.closed for connection in db.connections)


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("params", [{}, {"id": "bad"}, {"id": 2**63}])
def test_transcription_queries_reject_missing_or_invalid_id(transcription_client, endpoint, params):
    client, redis, db, source, token = transcription_client
    response = client.get(f"/analysis/{endpoint}", params=params, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert db.connections == redis.reads == [] and not source.subscribed


@pytest.mark.parametrize("state,active,transcript,expected_state,message", [
    (None, False, None, "NOT_STARTED", "尚未提交文字提取任务"),
    (None, True, None, "PROCESSING", "正在提取文字"),
    ("QUEUED", True, None, "QUEUED", "文字提取任务已排队"),
    ("PROCESSING", True, None, "PROCESSING", "正在提取文字"),
    ("QUEUED", True, "旧文本", "QUEUED", "文字提取任务已排队"),
    ("PROCESSING", True, "旧文本", "PROCESSING", "正在提取文字"),
    ("QUEUED", False, None, "FAILED", "文字提取任务已中断，请重新提交"),
    ("PROCESSING", False, " \n", "FAILED", "文字提取任务已中断，请重新提交"),
    ("QUEUED", False, "旧文本", "COMPLETED", "任务完成"),
    ("FAILED", True, None, "FAILED", "文字提取失败，请稍后重试"),
    ("NOT_STARTED", True, None, "NOT_STARTED", "尚未提交文字提取任务"),
    ("COMPLETED", False, None, "COMPLETED", "任务完成"),
    ("COMPLETED", False, "", "COMPLETED", "任务完成"),
    ("COMPLETED", False, "原始文本\n第二行", "COMPLETED", "任务完成"),
    ("BAD", True, None, "NOT_STARTED", "任务状态不可用"),
    (" processing ", True, None, "NOT_STARTED", "任务状态不可用"),
    ("BAD", False, "原始文本", "COMPLETED", "任务完成"),
    ("FAILED", False, "已保存文本", "COMPLETED", "任务完成"),
    (None, True, "已保存文本", "COMPLETED", "任务完成"),
])
def test_transcription_status_matches_java_state_precedence(
        transcription_client, state, active, transcript, expected_state, message):
    _, redis, db, _, _ = transcription_client
    db.row["transcript_text"] = transcript
    if state is not None:
        redis.values[STATE] = state
    if active:
        redis.values[ACTIVE] = "1"
    response = query(transcription_client)
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": {
        "state": expected_state, "result": transcript if expected_state == "COMPLETED" else None, "message": message,
    }}
    assert all(connection.closed for connection in db.connections) and redis.closes >= 2


@pytest.mark.parametrize("failure", ["state", "active"])
@pytest.mark.parametrize("saved", [True, False])
def test_transcription_redis_failure_falls_back_only_if_saved_text_exists(transcription_client, failure, saved):
    _, redis, db, _, _ = transcription_client
    db.row["transcript_text"] = " 已保存文本\n " if saved else None
    redis.values[STATE] = "PROCESSING"
    redis.fail_state, redis.fail_active = failure == "state", failure == "active"
    response = query(transcription_client)
    assert response.status_code == (200 if saved else 500)
    if saved:
        assert response.json()["data"] == {"state": "COMPLETED", "result": " 已保存文本\n ", "message": "任务完成"}
    else:
        assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}


def test_transcription_events_streams_snapshot_and_java_live_completion(transcription_client):
    _, redis, db, source, _ = transcription_client
    db.require_subscription = True
    redis.values.update({STATE: "PROCESSING", ACTIVE: "1"})
    response = query(transcription_client, "transcription-events")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache" and response.headers["x-accel-buffering"] == "no"
    assert frames(response) == [
        {"state": "PROCESSING", "result": None, "message": "正在提取文字", "stage": "TRANSCRIPTION"},
        {"state": "COMPLETED", "result": "转写文本\n第二行", "message": "任务完成", "stage": "COMPLETED"},
    ]
    assert source.closed and all(connection.closed for connection in db.connections)


def test_transcription_events_reads_a_fresh_database_snapshot_after_subscription(transcription_client):
    _, _, db, source, _ = transcription_client
    db.require_subscription = True

    def finish_before_subscribed():
        # Completion was committed before registration, so no notification was received.
        db.row["transcript_text"] = "刚完成的转写"

    source.on_subscribe = finish_before_subscribed
    response = query(transcription_client, "transcription-events")
    assert frames(response) == [{"state": "COMPLETED", "result": "刚完成的转写", "message": "任务完成", "stage": "TRANSCRIPTION"}]
    assert len(db.connections) == 2 and db.connections[0] is not db.connections[1]
    assert source.closed and source.live == [notification()]


def test_transcription_events_completion_during_snapshot_replaces_old_snapshot(transcription_client):
    _, redis, db, source, _ = transcription_client
    redis.values.update({STATE: "PROCESSING", ACTIVE: "1"})
    db.during_snapshot = lambda: source.pending.append(notification())
    response = query(transcription_client, "transcription-events")
    assert [item["state"] for item in frames(response)] == ["COMPLETED"]


@pytest.mark.parametrize("owner,status", [(None, 404), (9, 403)])
def test_transcription_events_rechecks_ownership_after_subscription(transcription_client, owner, status):
    _, _, db, source, _ = transcription_client
    source.on_subscribe = lambda: setattr(db, "row", None if owner is None else {**db.row, "user_id": owner})
    response = query(transcription_client, "transcription-events")
    assert response.status_code == status and response.headers["content-type"].startswith("application/json")
    assert source.closed and all(connection.closed for connection in db.connections)


def test_transcription_events_filters_other_media_analysis_and_bad_messages(transcription_client):
    _, _, _, source, _ = transcription_client
    source.live = [notification(key="transcription:9:default"), notification(key="analysis:8:goal"),
                   "broken", notification(stage="INVALID"), notification("PROCESSING"), notification()]
    response = query(transcription_client, "transcription-events")
    assert [item["state"] for item in frames(response)] == ["NOT_STARTED", "PROCESSING", "COMPLETED"]


@pytest.mark.parametrize("failure", ["subscribe", "snapshot", "redis"])
def test_transcription_events_returns_json_errors_before_stream_headers_and_closes_resources(transcription_client, failure):
    _, redis, db, source, _ = transcription_client
    source.fail_subscribe, db.fail_snapshot, redis.fail_state = failure == "subscribe", failure == "snapshot", failure == "redis"
    response = query(transcription_client, "transcription-events")
    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert source.closed and all(connection.closed for connection in db.connections)


def test_transcription_events_releases_database_before_streaming_and_ends_on_disconnect(transcription_client):
    _, _, db, source, _ = transcription_client
    original = source.get_message

    async def check_connections(timeout):
        assert all(connection.closed for connection in db.connections)
        return await original(timeout)

    source.get_message = check_connections
    source.live.clear()
    response = query(transcription_client, "transcription-events")
    assert response.status_code == 200 and len(frames(response)) == 1 and source.closed


def test_transcription_events_failure_notification_is_terminal(transcription_client):
    _, _, _, source, _ = transcription_client
    source.live = [notification("FAILED", stage="FAILED", message="文字提取失败，请稍后重试"), notification()]
    response = query(transcription_client, "transcription-events")
    assert [item["state"] for item in frames(response)] == ["NOT_STARTED", "FAILED"]
    assert source.closed and len(source.live) == 1


def test_transcription_repository_selects_text_and_owner_with_parameterized_id():
    class Cursor:
        closed = False

        def execute(self, sql, params):
            self.sql, self.params = sql, params

        def fetchone(self):
            return {"id": 8, "user_id": 7, "file_path": "video", "transcript_text": "文本"}

        def close(self):
            self.closed = True

    class Connection:
        def __init__(self):
            self.cur = Cursor()

        def cursor(self, dictionary=False):
            assert dictionary
            return self.cur

    repository = object.__new__(MysqlMediaRepository)
    repository.connection = connection = Connection()
    assert repository.get_transcription_by_id(8)["transcript_text"] == "文本"
    assert "transcript_text" in connection.cur.sql and "user_id" in connection.cur.sql
    assert "WHERE id = %s LIMIT 1" in connection.cur.sql and connection.cur.params == (8,)
    assert connection.cur.closed
