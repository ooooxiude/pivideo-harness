from contextlib import closing
from typing import Protocol

from .auth import AuthError
from .analysis_submit import AnalysisSubmitError


class FailedTaskRepository(Protocol):
    def latest(self) -> list[dict]: ...

    def get_by_id(self, task_id: int) -> dict | None: ...

    def mark_requeued(self, task_id: int) -> bool: ...

    def close(self) -> None: ...


def require_admin(user_id: int, user_repository_factory) -> None:
    with closing(user_repository_factory()) as repository:
        role = repository.get_user_role(user_id)
    if role != "ADMIN":
        raise AuthError(403, 40300, "仅管理员可操作失败任务")


def failed_task_view(row: dict) -> dict:
    fields = {
        "id": "id", "mediaId": "media_id", "action": "action", "mode": "mode", "userGoal": "user_goal",
        "attemptCount": "attempt_count", "errorType": "error_type", "errorMessage": "error_message", "status": "status",
    }
    result = {field: row.get(column) for field, column in fields.items()}
    for field, column in (("createdAt", "created_at"), ("updatedAt", "updated_at")):
        value = row.get(column)
        result[field] = value.isoformat(timespec="milliseconds" if value.microsecond else "seconds") if value is not None else None
    return result


class FailedAnalysisService:
    def __init__(self, repository: FailedTaskRepository, redis_client, publisher_factory):
        self.repository = repository
        self.redis = redis_client
        self.publisher_factory = publisher_factory

    def replay(self, task_id: int) -> None:
        raise AnalysisSubmitError(409, "暂不支持管理员重放，请由视频所有者重新提交研究")
