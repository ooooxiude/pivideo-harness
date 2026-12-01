import json

import pytest

from app.database import MysqlFailedTaskRepository, MysqlMediaRepository


class Cursor:
    def __init__(self):
        self.statements = []
        self.rowcount = 1
        self.row = (1,)
        self.fail_at = None
        self.closed = False

    def execute(self, sql, params):
        self.statements.append((sql, params))
        if len(self.statements) == self.fail_at:
            raise RuntimeError("database failed")

    def fetchone(self):
        return self.row

    def close(self):
        self.closed = True


class Connection:
    def __init__(self):
        self.cur = Cursor()
        self.commits = self.rollbacks = 0

    def cursor(self):
        return self.cur

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


@pytest.fixture
def media():
    repo = object.__new__(MysqlMediaRepository)
    repo.connection = Connection()
    return repo


@pytest.fixture
def failed():
    repo = object.__new__(MysqlFailedTaskRepository)
    repo.connection = Connection()
    return repo


@pytest.mark.parametrize("transcript", [None, "new transcript"])
def test_summary_update_is_narrow_and_preserves_concurrent_transcript(media, transcript):
    assert media.update_analysis(8, "summary", transcript)
    sql, params = media.connection.cur.statements[0]
    assert sql.startswith("UPDATE media_files SET ai_summary = %s")
    assert "WHERE id = %s" in sql
    assert params[0] == "summary" and params[-1] == 8
    for unrelated in ("filename", "file_path", "status", "content_hash", "user_id"):
        assert unrelated not in sql
    if transcript is None:
        assert "transcript_text" not in sql and params == ("summary", 8)
    else:
        assert "CASE WHEN" in sql and "IS NULL" in sql and "TRIM(transcript_text)" in sql
        assert "ELSE transcript_text END" in sql
        assert params == ("summary", "new transcript", 8)
    assert media.connection.commits == 1 and media.connection.cur.closed


@pytest.mark.parametrize("exists", [False, True])
def test_identical_update_distinguishes_deleted_row_without_rewriting_it(media, exists):
    media.connection.cur.rowcount = 0
    media.connection.cur.row = (1,) if exists else None
    assert media.update_analysis(8, "same") is exists
    assert media.connection.cur.statements[1] == (
        "SELECT 1 FROM media_files WHERE id = %s LIMIT 1", (8,))
    assert media.connection.commits == 1 and media.connection.rollbacks == 0


def test_summary_error_rolls_back_and_closes(media):
    media.connection.cur.fail_at = 1
    with pytest.raises(RuntimeError, match="database failed"):
        media.update_analysis(8, "summary", "transcript")
    assert media.connection.commits == 0 and media.connection.rollbacks == 1
    assert media.connection.cur.closed


@pytest.mark.parametrize("plan", [None, {"understoodGoal": "学习", "tasks": ["任务一"]}])
def test_revision_replaces_only_this_goal_in_one_transaction(media, plan):
    marker = {"plan": plan, "applied": True}
    media.apply_revision(8, "abc", marker)
    statements = media.connection.cur.statements
    assert statements[0] == (
        "DELETE FROM agent_checkpoints WHERE media_id = %s AND checkpoint_key LIKE %s",
        (8, "goal:abc:%"))
    entries = {params[1]: params for sql, params in statements[1:]}
    assert json.loads(entries["revision:abc"][3]) == marker
    assert entries["revision:abc"][2] == "REVISION_APPLIED"
    if plan is None:
        assert len(entries) == 1
    else:
        assert json.loads(entries["goal:abc:plan"][3]) == plan
        assert entries["goal:abc:stage"] == (8, "goal:abc:stage", "REVISION_APPLIED", None)
    assert all("ON DUPLICATE KEY UPDATE" in sql for sql, _ in statements[1:])
    assert media.connection.commits == 1 and media.connection.rollbacks == 0
    assert media.connection.cur.closed


@pytest.mark.parametrize("fail_at", [1, 2, 3, 4])
def test_revision_write_error_rolls_back_deletion_and_all_writes(media, fail_at):
    media.connection.cur.fail_at = fail_at
    with pytest.raises(RuntimeError, match="database failed"):
        media.apply_revision(8, "abc", {"plan": {"tasks": ["one"]}, "applied": True})
    assert media.connection.commits == 0 and media.connection.rollbacks == 1
    assert media.connection.cur.closed


def ledger_row(failed):
    sql, params = failed.connection.cur.statements[0]
    columns = sql.split("(", 1)[1].split(")", 1)[0].replace(" ", "").split(",")
    return dict(zip(columns, params))


def test_failure_ledger_uses_original_task_and_safe_root_exception(failed):
    root = ValueError("Bearer abcdefghijkl token=abcdefgh api-key:12345678 sk-abcdefghijklmnop")
    wrapper = RuntimeError("wrapper")
    wrapper.__cause__ = root
    failed.record_failure({"mediaId": 8, "action": "START_ANALYSIS", "mode": " review ",
        "contentHash": "hash", "userGoal": "goal"}, 3, wrapper)
    row = ledger_row(failed)
    assert row["media_id"] == 8 and row["action"] == "START_ANALYSIS"
    assert row["mode"] == "REVIEW" and row["content_hash"] == "hash" and row["user_goal"] == "goal"
    assert row["attempt_count"] == 3 and row["error_type"] == "ValueError"
    assert row["error_message"] == "Bearer **** token=**** api-key:**** ****"
    assert row["status"] == "FAILED" and row["created_at"] == row["updated_at"]
    assert failed.connection.commits == 1 and failed.connection.cur.closed


@pytest.mark.parametrize("message", [None, [], {}, {"mediaId": None, "action": " ", "userGoal": "", "mode": "bad"}])
def test_poison_failure_ledger_has_replay_safe_sentinels(failed, message):
    failed.record_failure(message, 1, ValueError("bad"))
    row = ledger_row(failed)
    assert row["media_id"] == -1 and row["action"] == "UNKNOWN" and row["mode"] == "GENERAL"
    assert row["content_hash"] == "unknown" and row["user_goal"] == "(消息缺少分析目标)"


def test_failure_ledger_limits_utf16_without_splitting_non_bmp_characters(failed):
    failed.record_failure({"mediaId": 1, "action": "😀" * 32, "contentHash": "😀" * 128,
        "userGoal": "😀" * 500}, 3, ValueError("😀" * 1000))
    row = ledger_row(failed)
    assert row["action"] == "😀" * 16
    assert row["content_hash"] == "😀" * 64
    assert row["user_goal"] == "😀" * 250
    assert row["error_message"] == "😀" * 500
    row["error_message"].encode("utf-8")


def test_failure_cause_cycles_are_bounded(failed):
    one, two = RuntimeError("one"), ValueError("two")
    one.__cause__, two.__cause__ = two, one
    failed.record_failure({}, 1, one)
    assert ledger_row(failed)["error_type"] in ("ValueError", "RuntimeError")


def test_ledger_insert_error_rolls_back_and_closes(failed):
    failed.connection.cur.fail_at = 1
    with pytest.raises(RuntimeError, match="database failed"):
        failed.record_failure({}, 1, ValueError("bad"))
    assert failed.connection.commits == 0 and failed.connection.rollbacks == 1
    assert failed.connection.cur.closed
