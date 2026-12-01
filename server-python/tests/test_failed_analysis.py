import copy
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.analysis_submit import goal_digest
from app.database import get_user_repository
from app.main import app
from test_analysis_submit import submit_client


GOAL = "核查观点"


def keys(goal=GOAL, mode="GENERAL"):
    digest = goal_digest(goal.strip(), mode)
    return f"analysis:active:media-8:{digest}", f"analysis:attempts:media-8:{digest}"


@pytest.fixture
def admin_client(submit_client):
    from app.database import get_failed_task_repository

    client, redis, _, publisher, token = submit_client

    class Users:
        role = "ADMIN"
        closed = False

        def get_user_role(self, user_id):
            assert user_id == 7
            return self.role

        def close(self):
            self.closed = True

    class Tasks:
        def __init__(self):
            self.row = {"id": 10, "media_id": 8, "action": "START_ANALYSIS", "mode": "GENERAL",
                        "content_hash": "A" * 32, "user_goal": GOAL, "attempt_count": 3,
                        "error_type": "ProviderError", "error_message": "token=****", "status": "FAILED",
                        "created_at": datetime(2026, 10, 29, 8, 9, 10, 123000),
                        "updated_at": datetime(2026, 10, 29, 8, 9, 11)}
            self.rows = None
            self.opens, self.reads, self.updates = 0, [], []
            self.closed = self.update_failure = self.update_missing = False

        def latest(self):
            self.reads.append("latest")
            return self.rows if self.rows is not None else [self.row]

        def get_by_id(self, task_id):
            self.reads.append(task_id)
            return copy.deepcopy(self.row)

        def mark_requeued(self, task_id):
            assert len(publisher.messages) == 1, "ledger updated before RocketMQ accepted the message"
            self.updates.append(task_id)
            if self.update_failure:
                raise RuntimeError("ledger unavailable")
            if self.update_missing:
                return False
            self.row["status"] = "REQUEUED"
            return True

        def close(self):
            self.closed = True

    users, tasks = Users(), Tasks()

    def open_tasks():
        tasks.opens += 1
        return tasks

    app.dependency_overrides[get_user_repository] = lambda: lambda: users
    app.dependency_overrides[get_failed_task_repository] = lambda: open_tasks
    return client, redis, users, tasks, publisher, token


def request(context, action="latest", task_id=10):
    client, *_, token = context
    headers = {"Authorization": f"Bearer {token}"}
    return (client.get("/admin/failed-analysis", headers=headers) if action == "latest"
            else client.post(f"/admin/failed-analysis/{task_id}/replay", headers=headers))


@pytest.mark.parametrize("action", ["latest", "replay"])
def test_failed_task_admin_endpoints_require_login(action):
    client = TestClient(app)
    response = client.get("/admin/failed-analysis") if action == "latest" else client.post("/admin/failed-analysis/10/replay")
    assert response.status_code == 401


@pytest.mark.parametrize("action", ["latest", "replay"])
@pytest.mark.parametrize("role", [None, "USER", "admin"])
def test_admin_role_is_required_before_accessing_failed_records(admin_client, action, role):
    _, _, users, tasks, publisher, _ = admin_client
    users.role = role
    response = request(admin_client, action)
    assert response.status_code == 403
    assert response.json() == {"code": 40300, "message": "仅管理员可操作失败任务", "data": None}
    assert users.closed and tasks.opens == 0 and publisher.messages == []


def test_admin_latest_returns_java_view_without_internal_hash(admin_client):
    _, _, users, tasks, _, _ = admin_client
    response = request(admin_client)
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": [{
        "id": 10, "mediaId": 8, "action": "START_ANALYSIS", "mode": "GENERAL", "userGoal": GOAL,
        "attemptCount": 3, "errorType": "ProviderError", "errorMessage": "token=****", "status": "FAILED",
        "createdAt": "2026-10-29T08:09:10.123", "updatedAt": "2026-10-29T08:09:11",
    }]}
    assert tasks.reads == ["latest"] and users.closed and tasks.closed


def test_admin_latest_empty_and_role_changes_are_respected(admin_client):
    _, _, users, tasks, _, _ = admin_client
    tasks.rows = []
    assert request(admin_client).json()["data"] == []
    users.role = "USER"
    assert request(admin_client).status_code == 403
    assert tasks.opens == 1


def test_admin_replay_resets_attempts_sends_java_message_updates_ledger_and_notifies(admin_client):
    _, redis, users, tasks, publisher, _ = admin_client
    tasks.row.update({"user_goal": "  " + GOAL + "  ", "mode": " review "})
    active, attempts = keys(mode="REVIEW")
    redis.values[attempts] = "3"
    response = request(admin_client, "replay")
    assert response.status_code == 202
    assert response.json() == {"code": 0, "message": "success", "data": None}
    assert redis.values[active] == "8" and redis.ttls[active] == 6 * 3600
    assert attempts not in redis.values
    assert publisher.messages == [{"mediaId": 8, "action": "START_ANALYSIS", "contentHash": "a" * 32,
                                   "userGoal": "  " + GOAL + "  ", "mode": "REVIEW"}]
    assert tasks.row["status"] == "REQUEUED" and tasks.updates == [10]
    assert redis.events == [("dovideo:task-events", {
        "key": "analysis:8:" + goal_digest(GOAL, "REVIEW"), "event": {
            "state": "QUEUED", "result": None, "message": "失败任务已由管理员重新入队", "stage": "MANUAL_REPLAY",
        },
    })]
    assert tasks.closed and users.closed and redis.closed


@pytest.mark.parametrize("mode", [None, "LEGACY"])
def test_replay_uses_general_for_historical_unknown_modes_and_fallback_hash(admin_client, mode):
    _, _, _, tasks, publisher, _ = admin_client
    tasks.row.update({"mode": mode, "action": "REVISE_ANALYSIS", "content_hash": "invalid-hash"})
    assert request(admin_client, "replay").status_code == 202
    assert publisher.messages[0] == {"mediaId": 8, "action": "REVISE_ANALYSIS", "contentHash": "media-8",
                                     "userGoal": GOAL, "mode": "GENERAL"}


@pytest.mark.parametrize("changes,status,message", [
    (None, 404, "失败任务不存在"),
    ({"status": "REQUEUED"}, 400, "该失败任务已经重放"),
    ({"media_id": -1}, 400, "该记录来自非法任务消息，缺少可重放的原始参数"),
    ({"media_id": None}, 400, "该记录来自非法任务消息，缺少可重放的原始参数"),
    ({"action": "UNKNOWN"}, 400, "该记录来自非法任务消息，缺少可重放的原始参数"),
    ({"user_goal": " "}, 400, "analysis goal is required"),
])
def test_replay_rejects_missing_already_requeued_and_placeholder_records(admin_client, changes, status, message):
    _, redis, _, tasks, publisher, _ = admin_client
    tasks.row = {**tasks.row, **changes} if changes is not None else None
    response = request(admin_client, "replay")
    assert response.status_code == status
    assert response.json() == {"code": status * 100, "message": message, "data": None}
    assert publisher.messages == tasks.updates == [] and redis.events == []
    assert keys()[0] not in redis.values


def test_duplicate_replay_preserves_existing_lock_and_attempt_counter(admin_client):
    _, redis, _, tasks, publisher, _ = admin_client
    active, attempts = keys()
    redis.values.update({active: "existing", attempts: "3"})
    response = request(admin_client, "replay")
    assert response.status_code == 400 and response.json()["message"] == "相同任务正在处理中"
    assert redis.values[active] == "existing" and redis.values[attempts] == "3"
    assert publisher.messages == tasks.updates == []


def test_mq_failure_releases_active_without_updating_ledger(admin_client):
    _, redis, _, tasks, publisher, _ = admin_client
    publisher.fail = True
    response = request(admin_client, "replay")
    assert response.status_code == 500 and keys()[0] not in redis.values
    assert tasks.row["status"] == "FAILED" and tasks.updates == [] and redis.events == []


@pytest.mark.parametrize("failure", ["error", "zero_rows"])
def test_bookkeeping_failure_after_send_keeps_lock_and_prevents_duplicate_dispatch(admin_client, failure):
    _, redis, _, tasks, publisher, _ = admin_client
    tasks.update_failure, tasks.update_missing = failure == "error", failure == "zero_rows"
    response = request(admin_client, "replay")
    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert keys()[0] in redis.values and tasks.row["status"] == "FAILED"
    assert request(admin_client, "replay").status_code == 400
    assert len(publisher.messages) == 1 and redis.events == []


def test_notification_failure_does_not_undo_successful_replay(admin_client):
    _, redis, _, tasks, publisher, _ = admin_client
    redis.event_fail = True
    assert request(admin_client, "replay").status_code == 202
    assert len(publisher.messages) == 1 and tasks.row["status"] == "REQUEUED" and keys()[0] in redis.values


def test_attempt_counter_reset_failure_releases_active_without_sending(admin_client):
    _, redis, _, tasks, publisher, _ = admin_client
    original_delete = redis.delete

    def delete(key):
        if key.startswith("analysis:attempts:"):
            raise RuntimeError("counter reset unavailable")
        original_delete(key)

    redis.delete = delete
    assert request(admin_client, "replay").status_code == 500
    assert keys()[0] not in redis.values and publisher.messages == tasks.updates == []


@pytest.mark.parametrize("task_id", ["invalid", 2**63])
def test_replay_rejects_invalid_path_id_with_java_error_envelope(admin_client, task_id):
    _, _, _, tasks, publisher, _ = admin_client
    response = request(admin_client, "replay", task_id)
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert tasks.opens == 0 and publisher.messages == []
