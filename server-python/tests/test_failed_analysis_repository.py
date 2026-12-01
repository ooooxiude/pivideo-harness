import pytest

from app.database import MysqlUserRepository


class Cursor:
    def __init__(self, row=None, rows=None, rowcount=1, fail=False):
        self.row, self.rows, self.rowcount, self.fail = row, rows or [], rowcount, fail
        self.calls, self.closed = [], False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        if self.fail:
            raise RuntimeError("database unavailable")

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows

    def close(self):
        self.closed = True


class Connection:
    def __init__(self, cursor):
        self.cur, self.committed, self.rolled_back = cursor, False, False

    def cursor(self, dictionary=False):
        return self.cur

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def repository(cursor):
    from app.database import MysqlFailedTaskRepository

    repo = object.__new__(MysqlFailedTaskRepository)
    repo.connection = Connection(cursor)
    return repo


def test_failure_record_keeps_explicitly_translated_pi_diagnostic():
    from app.pi_agent import PiOutputError
    from urllib.error import HTTPError
    cursor = Cursor()
    try:
        try:
            raise HTTPError("http://127.0.0.1", 422, "Unprocessable", {}, None)
        except HTTPError:
            raise PiOutputError(502, "Pi Agent: Executor omitted required mode sections") from None
    except PiOutputError as error:
        repository(cursor).record_failure({"mediaId": 4, "action": "START_ANALYSIS", "userGoal": "goal"}, 1, error)
    assert "Pi Agent: Executor omitted required mode sections" in cursor.calls[0][1]


def test_admin_role_lookup_reads_only_role_by_parameterized_user_id():
    cursor = Cursor(row=("ADMIN",))
    repo = object.__new__(MysqlUserRepository)
    repo.connection = Connection(cursor)
    assert repo.get_user_role(7) == "ADMIN"
    assert cursor.calls == [("SELECT role FROM users WHERE id = %s LIMIT 1", (7,))]
    assert cursor.closed


def test_failed_task_latest_is_limited_and_sorted_and_excludes_internal_hash():
    cursor = Cursor(rows=[{"id": 10}, {"id": 9}])
    assert repository(cursor).latest() == [{"id": 10}, {"id": 9}]
    sql, params = cursor.calls[0]
    assert "FROM failed_analysis_tasks ORDER BY id DESC LIMIT 100" in sql
    assert "content_hash" not in sql and params == () and cursor.closed


def test_failed_task_lookup_uses_parameterized_id_and_reads_hash_for_replay():
    cursor = Cursor(row={"id": 10, "content_hash": "a" * 32})
    assert repository(cursor).get_by_id(10) == cursor.row
    sql, params = cursor.calls[0]
    assert "content_hash" in sql and "WHERE id = %s LIMIT 1" in sql
    assert params == (10,) and cursor.closed


@pytest.mark.parametrize("rowcount,fail", [(1, False), (0, False), (1, True)])
def test_failed_task_update_commits_or_rolls_back_and_checks_affected_rows(rowcount, fail):
    cursor = Cursor(rowcount=rowcount, fail=fail)
    repo = repository(cursor)
    if fail:
        with pytest.raises(RuntimeError, match="database unavailable"):
            repo.mark_requeued(10)
    else:
        assert repo.mark_requeued(10) == (rowcount == 1)
    sql, params = cursor.calls[0]
    assert "UPDATE failed_analysis_tasks SET status = 'REQUEUED', updated_at = " in sql
    assert "WHERE id = %s" in sql and params[-1] == 10
    assert repo.connection.committed == (not fail) and repo.connection.rolled_back == fail and cursor.closed
