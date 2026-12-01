import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.analysis_history import history_item
from app.analysis_submit import goal_digest
from app.database import MysqlMediaRepository, get_media_repository
from app.main import app, current_user_id


def saved(goal="整理课程要点", mode="LEARNING", passed=True):
    digest = goal_digest(goal, mode)
    return {"media_id": 8, "filename": "课程.mp4", "checkpoint_key": f"goal:{digest}:result",
            "updated_at": datetime(2026, 11, 24, 12, 30), "payload": json.dumps({
                "goal": goal, "result": {"title": "课程笔记", "conclusions": ["要点一"],
                                          "evidence": [], "suggestions": []},
                "critique": {"passed": passed}})}


@pytest.fixture
def history_client():
    class Repository:
        def __init__(self):
            self.rows = [saved()]
            self.owner = 7
            self.closed = False
            self.request = None

        def list_analysis_history(self, user_id, limit, offset):
            self.request = (user_id, limit, offset)
            return self.rows[offset:offset + limit]

        def get_by_id(self, media_id):
            return {"user_id": self.owner, "file_path": "fake.mp4", "filename": "课程.mp4"}

        def get_checkpoint_payload(self, media_id, key):
            return next((r["payload"] for r in self.rows if r["media_id"] == media_id and r["checkpoint_key"] == key), None)

        def close(self):
            self.closed = True

    repo = Repository()
    app.dependency_overrides[current_user_id] = lambda: 7
    app.dependency_overrides[get_media_repository] = lambda: lambda: repo
    try:
        yield TestClient(app, raise_server_exceptions=False), repo
    finally:
        app.dependency_overrides.clear()


def test_list_paginates_and_does_not_send_report_payload(history_client):
    client, repo = history_client
    repo.rows.append(saved("总结视频", "GENERAL"))
    data = client.get("/analysis/history?limit=1").json()["data"]
    assert repo.request == (7, 2, 0) and repo.closed
    assert data["hasMore"] is True
    assert len(data["items"]) == 1 and data["items"][0]["mode"] == "LEARNING"
    assert "payload" not in data["items"][0] and "content" not in data["items"][0]
    assert client.get("/analysis/history?offset=1&limit=1").json()["data"]["hasMore"] is False


def test_detail_preserves_warning_and_is_available_without_redis(history_client):
    client, repo = history_client
    repo.rows = [saved(passed=False)]
    digest = goal_digest("整理课程要点", "LEARNING")
    response = client.get(f"/analysis/history/8/{digest}")
    data = response.json()["data"]
    assert response.status_code == 200 and data["available"]
    assert data["warning"] and "结果提示" in data["content"] and "要点一" in data["content"]
    assert repo.closed


def test_detail_denies_other_user_and_deleted_result(history_client):
    client, repo = history_client
    digest = goal_digest("整理课程要点", "LEARNING")
    repo.owner = 9
    assert client.get(f"/analysis/history/8/{digest}").status_code == 403
    repo.owner = 7
    repo.rows = []
    assert client.get(f"/analysis/history/8/{digest}").status_code == 404


def test_corrupt_record_does_not_break_other_records(history_client):
    client, repo = history_client
    repo.rows += [{**saved(), "payload": "broken"}]
    data = client.get("/analysis/history").json()["data"]
    assert data["items"][0]["available"] is True
    assert data["items"][1]["available"] is False
    assert history_item(repo.rows[1], detail=True)["error"]


def test_saved_pi_follow_up_shows_question_instead_of_injected_context():
    row = saved("这是对同一视频的继续追问。请结合原始视频证据回答。\n已有分析：旧报告\n当前追问：第二个知识点是什么？")
    item = history_item(row)
    assert item["goal"] == "第二个知识点是什么？"
    assert item["mode"] == "LEARNING" and item["available"]


@pytest.mark.parametrize("path", ["/analysis/history?limit=0", "/analysis/history?offset=-1", "/analysis/history/8/invalid"])
def test_parameters_are_bounded(history_client, path):
    assert history_client[0].get(path).status_code == 400


def test_requires_authentication():
    assert TestClient(app).get("/analysis/history").status_code == 401


def test_repository_scopes_in_sql_and_orders_before_pagination():
    class Cursor:
        def execute(self, sql, params):
            assert "m.user_id = %s" in sql
            assert "JOIN media_files" in sql and "c.checkpoint_key LIKE %s" in sql
            assert "ORDER BY c.updated_at DESC" in sql and "LIMIT %s OFFSET %s" in sql
            assert params == (7, "goal:%:result", 21, 20)

        def fetchall(self):
            return [saved()]

        def close(self):
            self.closed = True

    class Connection:
        def cursor(self, dictionary=False):
            assert dictionary
            return cursor

    cursor = Cursor()
    repository = object.__new__(MysqlMediaRepository)
    repository.connection = Connection()
    assert len(repository.list_analysis_history(7, 21, 20)) == 1 and cursor.closed
