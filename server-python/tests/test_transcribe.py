import json
import threading

import pytest
from fastapi.testclient import TestClient

from app.database import MysqlMediaRepository, get_media_repository
from app.main import app
from app.storage import get_source_resolver
from test_transcription_status import transcription_client


ACTIVE, STATE = "transcription:active:8", "transcription:state:8"


@pytest.fixture
def transcribe_client(transcription_client):
    from app.asr import get_transcriber
    from app.transcription_tasks import get_transcription_dispatcher

    client, redis, db, source, token = transcription_client
    redis.events, redis.ttls = [], {}
    redis.fail_notification = redis.fail_state_write = False
    original_set = redis.set

    def set_value(key, value, ex=None, nx=False):
        if redis.fail_state_write and key == STATE:
            raise RuntimeError("state write unavailable")
        if nx and key in redis.values:
            return False
        redis.ttls[key] = ex
        original_set(key, value, ex)
        return True

    def publish(channel, payload):
        if redis.fail_notification:
            raise RuntimeError("notification unavailable")
        redis.events.append((channel, json.loads(payload)))

    redis.set = set_value
    redis.delete = lambda key: redis.values.pop(key, None)
    redis.publish = publish
    original_connect = db.connect
    db.updates, db.fail_lookup, db.fail_update = [], False, False

    def connect():
        if db.fail_lookup:
            raise RuntimeError("lookup failed")
        repository = original_connect()

        def update_transcript(media_id, text):
            if db.fail_update:
                raise RuntimeError("update failed")
            db.updates.append((media_id, text))
            if db.row is None:
                return False
            db.row["transcript_text"] = text
            return True

        repository.update_transcript = update_transcript
        return repository

    db.connect = connect

    class Transcriber:
        def __init__(self):
            self.inputs, self.failure, self.during_asr = [], None, None

        def transcribe(self, path):
            assert all(repository.closed for repository in db.connections), "database held during ASR"
            self.inputs.append(path)
            if self.during_asr:
                self.during_asr()
            if self.failure:
                raise self.failure
            return "新文本\n第二行"

    class Resolver:
        def readable_source(self, path):
            return path + "?signed=test"

    class Dispatcher:
        def __init__(self):
            self.jobs, self.reject = [], False

        def submit(self, job):
            assert ACTIVE in redis.values
            if self.reject:
                raise RuntimeError("queue full")
            self.jobs.append(job)

    transcriber, dispatcher = Transcriber(), Dispatcher()
    app.dependency_overrides[get_media_repository] = lambda: db.connect
    app.dependency_overrides[get_source_resolver] = lambda: Resolver
    app.dependency_overrides[get_transcriber] = lambda: lambda: transcriber
    app.dependency_overrides[get_transcription_dispatcher] = lambda: lambda: dispatcher
    return client, redis, db, dispatcher, transcriber, token


def transcribe(context, **params):
    client, *_, token = context
    return client.post("/analysis/transcribe", params={"id": 8, **params}, headers={"Authorization": f"Bearer {token}"})


def test_transcribe_requires_login():
    assert TestClient(app).post("/analysis/transcribe?id=8").status_code == 401


def test_transcribe_returns_202_before_asr_and_uses_shared_queue_state(transcribe_client):
    _, redis, db, dispatcher, transcriber, _ = transcribe_client
    response = transcribe(transcribe_client)
    assert response.status_code == 202
    assert response.json() == {"code": 0, "message": "success", "data": None}
    assert len(dispatcher.jobs) == 1 and transcriber.inputs == []
    assert redis.values[ACTIVE] == "1" and redis.ttls[ACTIVE] == 7200
    assert redis.values[STATE] == "QUEUED" and redis.ttls[STATE] == 7200
    assert redis.events == [("dovideo:task-events", {"key": "transcription:8:default", "event": {
        "state": "QUEUED", "result": None, "message": "文字提取任务已排队", "stage": "QUEUED",
    }})]
    assert all(repository.closed for repository in db.connections)


def test_transcription_worker_updates_only_text_invalidates_list_and_publishes_completion(transcribe_client):
    client, redis, db, dispatcher, transcriber, token = transcribe_client
    db.row.update({"ai_summary": "旧报告", "filename": "old.mp4"})
    transcriber.during_asr = lambda: db.row.update({"ai_summary": "并发完成的新报告", "filename": "renamed.mp4"})
    assert transcribe(transcribe_client).status_code == 202
    dispatcher.jobs.pop(0)()
    assert transcriber.inputs == ["video.mp4?signed=test"]
    assert db.updates == [(8, "新文本\n第二行")]
    assert db.row["ai_summary"] == "并发完成的新报告" and db.row["filename"] == "renamed.mp4"
    assert ACTIVE not in redis.values
    assert redis.values[STATE] == "COMPLETED" and redis.ttls[STATE] == 7 * 86400
    assert "media:list:v3:user:7:generation" in redis.values
    assert [event[1]["event"]["stage"] for event in redis.events] == ["QUEUED", "ASR", "COMPLETED"]
    response = client.get("/analysis/transcription-status?id=8", headers={"Authorization": f"Bearer {token}"})
    assert response.json()["data"] == {"state": "COMPLETED", "result": "新文本\n第二行", "message": "任务完成"}
    assert all(repository.closed for repository in db.connections)


def test_transcribe_duplicate_does_not_dispatch_or_overwrite_state(transcribe_client):
    _, redis, _, dispatcher, _, _ = transcribe_client
    redis.values.update({ACTIVE: "1", STATE: "PROCESSING"})
    response = transcribe(transcribe_client)
    assert response.status_code == 409
    assert response.json() == {"code": 40900, "message": "文字提取任务正在处理中", "data": None}
    assert dispatcher.jobs == [] and redis.values[STATE] == "PROCESSING" and redis.events == []


def test_transcribe_dispatch_failure_compensates_queued_state(transcribe_client):
    _, redis, _, dispatcher, _, _ = transcribe_client
    dispatcher.reject = True
    response = transcribe(transcribe_client)
    assert response.status_code == 503
    assert response.json() == {"code": 50300, "message": "任务队列已满，请稍后重试", "data": None}
    assert ACTIVE not in redis.values and redis.values[STATE] == "FAILED" and redis.ttls[STATE] == 600
    assert redis.events[-1][1]["event"]["stage"] == "DISPATCH_FAILED"


@pytest.mark.parametrize("failure", ["lookup", "asr", "update"])
def test_transcription_worker_failure_releases_active_and_preserves_old_text(transcribe_client, failure):
    _, redis, db, dispatcher, transcriber, _ = transcribe_client
    db.row["transcript_text"] = "旧文本"
    assert transcribe(transcribe_client).status_code == 202
    db.fail_lookup, db.fail_update = failure == "lookup", failure == "update"
    transcriber.failure = RuntimeError("provider failed") if failure == "asr" else None
    dispatcher.jobs.pop(0)()
    assert db.row["transcript_text"] == "旧文本" and ACTIVE not in redis.values
    assert redis.values[STATE] == "FAILED" and redis.ttls[STATE] == 3600
    assert redis.events[-1][1]["event"]["stage"] == "FAILED"
    assert all(repository.closed for repository in db.connections)


@pytest.mark.parametrize("when", ["before_worker", "during_asr"])
def test_transcription_worker_handles_media_deleted_while_queued_or_processing(transcribe_client, when):
    _, redis, db, dispatcher, transcriber, _ = transcribe_client
    assert transcribe(transcribe_client).status_code == 202
    if when == "before_worker":
        db.row = None
    else:
        transcriber.during_asr = lambda: setattr(db, "row", None)
    dispatcher.jobs.pop(0)()
    assert ACTIVE not in redis.values
    assert not any(event[1]["event"]["state"] == "COMPLETED" for event in redis.events)


@pytest.mark.parametrize("failure", ["notification", "state"])
def test_advisory_redis_failures_do_not_cancel_accepted_work(transcribe_client, failure):
    _, redis, db, dispatcher, _, _ = transcribe_client
    redis.fail_notification, redis.fail_state_write = failure == "notification", failure == "state"
    assert transcribe(transcribe_client).status_code == 202
    dispatcher.jobs.pop(0)()
    assert db.row["transcript_text"] == "新文本\n第二行" and ACTIVE not in redis.values


@pytest.mark.parametrize("row,status", [(None, 404), ({"id": 8, "user_id": 9, "file_path": "private"}, 403)])
def test_transcribe_checks_owner_before_queueing(transcribe_client, row, status):
    _, redis, db, dispatcher, _, _ = transcribe_client
    db.row = row
    assert transcribe(transcribe_client).status_code == status
    assert ACTIVE not in redis.values and dispatcher.jobs == []


def test_transcribe_accepts_form_and_query_id_overrides_form(transcribe_client):
    client, _, _, dispatcher, _, token = transcribe_client
    response = client.post("/analysis/transcribe", params={"id": 8}, data={"id": 99},
                           headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 202 and len(dispatcher.jobs) == 1


@pytest.mark.parametrize("params", [{}, {"id": "bad"}, {"id": 2**63}])
def test_transcribe_rejects_invalid_ids(transcribe_client, params):
    client, redis, _, dispatcher, _, token = transcribe_client
    response = client.post("/analysis/transcribe", params=params, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 400 and ACTIVE not in redis.values and dispatcher.jobs == []


def test_bounded_dispatcher_rejects_full_queue_and_releases_capacity():
    from app.transcription_tasks import TranscriptionDispatcher

    dispatcher = TranscriptionDispatcher(workers=1, queue_capacity=1)
    started, release = threading.Event(), threading.Event()

    def blocked():
        started.set()
        release.wait(3)

    try:
        first = dispatcher.submit(blocked)
        assert started.wait(1)
        second = dispatcher.submit(lambda: None)
        with pytest.raises(RuntimeError):
            dispatcher.submit(lambda: None)
        release.set()
        first.result(timeout=1)
        second.result(timeout=1)
        assert dispatcher.submit(lambda: 42).result(timeout=1) == 42
    finally:
        release.set()
        dispatcher.shutdown()
    with pytest.raises(RuntimeError):
        dispatcher.submit(lambda: None)


def test_real_dispatcher_returns_before_asr_and_completes_in_background(transcribe_client):
    from app.transcription_tasks import TranscriptionDispatcher, get_transcription_dispatcher

    _, redis, db, _, transcriber, _ = transcribe_client
    started, release = threading.Event(), threading.Event()

    def block_asr():
        started.set()
        assert release.wait(3)

    transcriber.during_asr = block_asr
    dispatcher = TranscriptionDispatcher(workers=1, queue_capacity=1)
    app.dependency_overrides[get_transcription_dispatcher] = lambda: lambda: dispatcher
    try:
        assert transcribe(transcribe_client).status_code == 202
        assert started.wait(1) and db.row["transcript_text"] is None
        assert redis.values[STATE] == "PROCESSING" and ACTIVE in redis.values
    finally:
        release.set()
        dispatcher.shutdown()
    assert db.row["transcript_text"] == "新文本\n第二行" and ACTIVE not in redis.values


@pytest.mark.parametrize("changed,exists,failure", [(1, True, False), (0, True, False), (0, False, False), (0, False, True)])
def test_transcript_update_writes_only_one_column_and_distinguishes_unchanged_from_deleted(changed, exists, failure):
    class Cursor:
        rowcount, closed = changed, False

        def __init__(self):
            self.calls = []

        def execute(self, sql, params):
            self.calls.append((sql, params))
            if failure:
                raise RuntimeError("write failed")

        def fetchone(self):
            return (1,) if exists else None

        def close(self):
            self.closed = True

    class Connection:
        def __init__(self):
            self.cur, self.committed, self.rolled_back = Cursor(), False, False

        def cursor(self):
            return self.cur

        def commit(self):
            self.committed = True

        def rollback(self):
            self.rolled_back = True

    repository = object.__new__(MysqlMediaRepository)
    repository.connection = connection = Connection()
    if failure:
        with pytest.raises(RuntimeError, match="write failed"):
            repository.update_transcript(8, "新文本")
    else:
        assert repository.update_transcript(8, "新文本") == exists
    assert connection.cur.calls[0] == ("UPDATE media_files SET transcript_text = %s WHERE id = %s", ("新文本", 8))
    assert connection.committed == (not failure) and connection.rolled_back == failure and connection.cur.closed
