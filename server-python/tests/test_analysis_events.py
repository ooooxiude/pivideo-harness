import asyncio
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app.database import get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store


GOAL = "总结视频"
DIGEST = hashlib.sha256(GOAL.encode()).hexdigest()
EVENT_KEY = f"analysis:8:{DIGEST}"
CHECKPOINT_KEY = f"agent:checkpoint:8:goal:{DIGEST}"
ACTIVE_KEY = f"analysis:active:media-8:{DIGEST}"


def notification(state="COMPLETED", key=EVENT_KEY, **overrides):
    return json.dumps({"key": key, "event": {
        "state": state, "result": "报告\n第二行" if state == "COMPLETED" else None,
        "message": "任务完成" if state == "COMPLETED" else "正在分析",
        "stage": "COMPLETED" if state == "COMPLETED" else "EXECUTOR_STARTED", **overrides,
    }})


@pytest.fixture
def event_client():
    from app.task_events import get_task_event_source

    class Source:
        def __init__(self):
            self.pending = []
            self.live = [notification()]
            self.subscribed = False
            self.closed = False
            self.fail_subscribe = False

        async def subscribe(self):
            self.subscribed = True
            if self.fail_subscribe:
                raise RuntimeError("pubsub unavailable")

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
            self.values = {ACTIVE_KEY: "8"}
            self.hashes = {}
            self.closed = False

        def get(self, key):
            return self.values.get(key)

        def set(self, key, value, ex=None):
            self.values[key] = value

        def hget(self, key, field):
            return self.hashes.get(key, {}).get(field)

        def hset(self, key, mapping):
            self.hashes.setdefault(key, {}).update(mapping)

        def hdel(self, key, field):
            self.hashes.get(key, {}).pop(field, None)

        def expire(self, key, seconds):
            pass

        def exists(self, key):
            return int(key in self.values)

        def close(self):
            self.closed = True

    class Repository:
        def __init__(self, source):
            self.source = source
            self.row = {"id": 8, "user_id": 7, "file_path": "video.mp4"}
            self.closed = False
            self.during_snapshot = None
            self.fail_snapshot = False

        def get_by_id(self, media_id):
            return self.row

        def get_checkpoint_payload(self, media_id, key):
            assert self.source.subscribed, "snapshot read before subscription registration"
            if self.fail_snapshot:
                raise RuntimeError("database unavailable")
            if self.during_snapshot:
                callback, self.during_snapshot = self.during_snapshot, None
                callback()
            return None

        def get_checkpoint_stage(self, media_id, key):
            return None

        def close(self):
            self.closed = True

    source, redis = Source(), Redis()
    repository = Repository(source)

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    app.dependency_overrides[get_task_event_source] = lambda: lambda: source
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), redis, repository, source, token
    finally:
        app.dependency_overrides.clear()


def events(client, token, **params):
    return client.get("/analysis/analysis-events", params={"id": 8, "goal": GOAL, **params},
                      headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"})


def decode_events(response):
    result = []
    for frame in response.text.split("\n\n"):
        if not frame.strip() or frame.startswith(":"):
            continue
        assert frame.startswith("event: task-status\n")
        result.append(json.loads(frame.split("data: ", 1)[1]))
    return result


def test_analysis_events_requires_login():
    response = TestClient(app).get("/analysis/analysis-events?id=8&goal=summary")
    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_analysis_events_streams_snapshot_then_live_terminal_event(event_client):
    client, redis, repository, source, token = event_client
    response = events(client, token)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    assert decode_events(response) == [
        {"state": "QUEUED", "result": None, "message": "任务已排队", "stage": None},
        {"state": "COMPLETED", "result": "报告\n第二行", "message": "任务完成", "stage": "COMPLETED"},
    ]
    assert source.closed and redis.closed and repository.closed


def test_analysis_events_does_not_send_stale_snapshot_after_live_completion(event_client):
    client, _, repository, source, token = event_client
    repository.during_snapshot = lambda: source.pending.append(notification())
    response = events(client, token)
    assert [event["state"] for event in decode_events(response)] == ["COMPLETED"]
    assert source.live == [notification()]
    assert source.closed


def test_analysis_events_completed_snapshot_closes_without_waiting_for_notification(event_client):
    client, redis, _, source, token = event_client
    redis.hashes[CHECKPOINT_KEY] = {"result": json.dumps({
        "goal": GOAL, "round": 1, "result": {"title": "已有报告"}, "critique": {"passed": True},
    }), "stage": "COMPLETED"}
    response = events(client, token)
    frames = decode_events(response)
    assert len(frames) == 1
    assert frames[0]["state"] == "COMPLETED"
    assert frames[0]["stage"] == "COMPLETED"
    assert "已有报告" in frames[0]["result"]
    assert source.closed


def test_analysis_events_filters_other_tasks_modes_and_invalid_messages(event_client):
    client, _, _, source, token = event_client
    source.live = [
        "not-json", "[]", json.dumps({"key": EVENT_KEY, "event": None}),
        notification(key="analysis:9:" + DIGEST), notification(key="transcription:8:default"),
        notification(key="analysis:8:different-mode"), notification(state="BAD"),
        notification(stage="UNKNOWN_STAGE"), notification(result={"bad": "type"}),
        notification(state="PROCESSING"), notification(),
    ]
    response = events(client, token)
    assert [event["state"] for event in decode_events(response)] == ["QUEUED", "PROCESSING", "COMPLETED"]


def test_analysis_events_uses_normalized_mode_and_goal_identity(event_client):
    client, redis, _, source, token = event_client
    digest = hashlib.sha256(("LEARNING␟" + GOAL).encode()).hexdigest()
    redis.values[f"analysis:active:media-8:{digest}"] = "8"
    source.live = [notification(), notification(key=f"analysis:8:{digest}")]
    response = events(client, token, goal="  " + GOAL + "  ", mode=" learning ")
    assert [event["state"] for event in decode_events(response)] == ["QUEUED", "COMPLETED"]


@pytest.mark.parametrize(("row", "status"), [(None, 404), ({"user_id": 9, "file_path": "private"}, 403)])
def test_analysis_events_checks_owner_before_subscription(event_client, row, status):
    client, _, repository, source, token = event_client
    repository.row = row
    response = events(client, token)
    assert response.status_code == status
    assert not source.subscribed
    assert repository.closed


@pytest.mark.parametrize("params", [{"goal": " "}, {"goal": "x" * 501}, {"mode": "AUTO"}])
def test_analysis_events_validates_before_subscription(event_client, params):
    client, _, _, source, token = event_client
    response = events(client, token, **params)
    assert response.status_code == 400
    assert not source.subscribed


def test_analysis_events_snapshot_error_is_json_before_stream_headers(event_client):
    client, redis, repository, source, token = event_client
    repository.fail_snapshot = True
    response = events(client, token)
    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert source.closed and repository.closed and redis.closed


def test_analysis_events_subscription_error_closes_resources(event_client):
    client, _, repository, source, token = event_client
    source.fail_subscribe = True
    response = events(client, token)
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    assert source.closed and repository.closed


def test_analysis_events_redis_disconnect_ends_stream_for_client_reconnect(event_client):
    client, _, _, source, token = event_client
    source.live.clear()
    response = events(client, token)
    assert response.status_code == 200
    assert [item["state"] for item in decode_events(response)] == ["QUEUED"]
    assert source.closed


def test_analysis_events_failed_event_is_terminal(event_client):
    client, _, _, source, token = event_client
    source.live = [notification(state="FAILED", stage="DEAD_LETTERED"), notification()]
    response = events(client, token)
    assert [item["state"] for item in decode_events(response)] == ["QUEUED", "FAILED"]
    assert len(source.live) == 1


def test_analysis_events_sends_heartbeat_comments(event_client, monkeypatch):
    monkeypatch.setattr("app.task_events.HEARTBEAT_SECONDS", 0)
    client, _, _, source, token = event_client
    source.live.insert(0, None)
    response = events(client, token)
    assert ": keep-alive\n\n" in response.text
    assert decode_events(response)[-1]["state"] == "COMPLETED"


def test_analysis_events_stream_timeout_closes_subscription(event_client, monkeypatch):
    monkeypatch.setattr("app.task_events.STREAM_TIMEOUT_SECONDS", 0)
    client, _, _, source, token = event_client
    response = events(client, token)
    assert [item["state"] for item in decode_events(response)] == ["QUEUED"]
    assert source.closed


def test_analysis_events_generator_cancellation_closes_subscription():
    from app.task_events import stream_events

    class Source:
        closed = False

        async def get_message(self, timeout):
            return None

        async def close(self):
            self.closed = True

    async def disconnected():
        return False

    async def run():
        source = Source()
        stream = stream_events(source, EVENT_KEY, {
            "state": "PROCESSING", "result": None, "message": "running", "stage": "EXECUTOR_STARTED",
        }, disconnected)
        assert "event: task-status" in await anext(stream)
        await stream.aclose()
        assert source.closed

    asyncio.run(run())


def test_redis_source_can_drain_buffered_message_across_async_parser_yield():
    from app.task_events import RedisTaskEventSource

    class PubSub:
        async def get_message(self, ignore_subscribe_messages, timeout):
            try:
                async with asyncio.timeout(timeout):
                    # redis-py's parser awaits even when a notification is ready.
                    await asyncio.sleep(0)
                    return {"type": "message", "data": notification()}
            except TimeoutError:
                return None

    async def run():
        source = object.__new__(RedisTaskEventSource)
        source.pubsub = PubSub()
        assert await source.get_message(timeout=0) == notification()

    asyncio.run(run())


def test_analysis_events_http_disconnect_cancels_wait_and_releases_subscription():
    from app.task_events import TaskEventResponse

    class Source:
        closed = False

        async def get_message(self, timeout):
            if timeout == 0:
                return None
            await asyncio.Event().wait()

        async def close(self):
            self.closed = True

    async def run():
        first_frame = asyncio.Event()
        source = Source()

        async def receive():
            await first_frame.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.body" and message.get("body"):
                first_frame.set()

        async def disconnected():
            return False

        response = TaskEventResponse(source, EVENT_KEY, {
            "state": "PROCESSING", "result": None, "message": "running", "stage": "EXECUTOR_STARTED",
        }, disconnected)
        await asyncio.wait_for(response({"type": "http", "asgi": {"spec_version": "2.3"}}, receive, send), 2)
        assert first_frame.is_set()
        assert source.closed

    asyncio.run(run())
