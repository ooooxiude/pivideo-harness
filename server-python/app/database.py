import json
import os
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

from .auth import DuplicateUserError
from .media import MediaAccessError


def connect_mysql():
    import mysql.connector

    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    parsed = urlparse(os.getenv("DB_URL", "jdbc:mysql://localhost:3307/media_db").removeprefix("jdbc:"))
    if parsed.scheme != "mysql" or not parsed.hostname or not parsed.path.strip("/"):
        raise ValueError("DB_URL 格式不正确")
    return mysql.connector.connect(
        host=parsed.hostname,
        port=parsed.port or 3306,
        database=parsed.path.lstrip("/"),
        user=os.environ["DB_USERNAME"],
        password=os.environ["DB_PASSWORD"],
        charset="utf8mb4",
        connection_timeout=3,
    )


class MysqlUserRepository:
    def __init__(self) -> None:
        self.connection = connect_mysql()

    def username_exists(self, username: str) -> bool:
        cursor = self.connection.cursor()
        try:
            cursor.execute("SELECT 1 FROM users WHERE username = %s LIMIT 1", (username,))
            return cursor.fetchone() is not None
        finally:
            cursor.close()

    def create_user(self, username: str, password_hash: str, nickname: str) -> int:
        import mysql.connector

        cursor = self.connection.cursor()
        try:
            cursor.execute(
                "INSERT INTO users (username, password, nickname, role) VALUES (%s, %s, %s, 'USER')",
                (username, password_hash, nickname),
            )
            user_id = cursor.lastrowid
            self.connection.commit()
            return user_id
        except mysql.connector.IntegrityError as error:
            self.connection.rollback()
            if error.errno == 1062:
                raise DuplicateUserError("该账号已存在") from error
            raise
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def get_user_by_username(self, username: str) -> dict | None:
        cursor = self.connection.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT id, username, password, nickname, avatar, role FROM users WHERE username = %s LIMIT 1",
                (username,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def get_user_role(self, user_id: int) -> str | None:
        cursor = self.connection.cursor()
        try:
            cursor.execute("SELECT role FROM users WHERE id = %s LIMIT 1", (user_id,))
            row = cursor.fetchone()
            return row[0] if row else None
        finally:
            cursor.close()

    def update_password(self, user_id: int, password_hash: str) -> None:
        cursor = self.connection.cursor()
        try:
            cursor.execute("UPDATE users SET password = %s WHERE id = %s", (password_hash, user_id))
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def close(self) -> None:
        self.connection.close()


def get_user_repository() -> Callable[[], MysqlUserRepository]:
    return MysqlUserRepository


class MysqlMediaRepository:
    def __init__(self) -> None:
        self.connection = connect_mysql()

    def create_media(self, filename: str, file_path: str, user_id: int, content_hash: str) -> dict:
        uploaded_at = datetime.now()
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                "INSERT INTO media_files "
                "(filename, file_path, user_id, content_hash, status, upload_time) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (filename, file_path, user_id, content_hash, "COMPLETED", uploaded_at),
            )
            media_id = cursor.lastrowid
            self.connection.commit()
            return {
                "id": media_id,
                "filename": filename,
                "status": "COMPLETED",
                "cover_url": None,
                "upload_time": uploaded_at,
            }
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def list_by_user(self, user_id: int) -> list[dict]:
        cursor = self.connection.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT id, filename, status, cover_url, upload_time "
                "FROM media_files WHERE user_id = %s ORDER BY id DESC",
                (user_id,),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def get_by_id(self, media_id: int) -> dict | None:
        cursor = self.connection.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT id, user_id, filename, status, cover_url, upload_time, file_path, content_hash "
                "FROM media_files WHERE id = %s LIMIT 1",
                (media_id,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def get_transcription_by_id(self, media_id: int) -> dict | None:
        cursor = self.connection.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT id, user_id, file_path, transcript_text "
                "FROM media_files WHERE id = %s LIMIT 1",
                (media_id,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def update_transcript(self, media_id: int, transcript: str) -> bool:
        cursor = self.connection.cursor()
        try:
            cursor.execute("UPDATE media_files SET transcript_text = %s WHERE id = %s", (transcript, media_id))
            exists = cursor.rowcount > 0
            if not exists:
                # mysql-connector reports zero changed rows for an identical rerun.
                cursor.execute("SELECT 1 FROM media_files WHERE id = %s LIMIT 1", (media_id,))
                exists = cursor.fetchone() is not None
            self.connection.commit()
            return exists
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()


    def delete_owned(self, media_id: int, user_id: int) -> None:
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                "DELETE FROM media_files WHERE id = %s AND user_id = %s",
                (media_id, user_id),
            )
            if cursor.rowcount != 1:
                raise MediaAccessError(404, 40400, "文件不存在")
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def list_analysis_history(self, user_id: int, limit: int, offset: int) -> list[dict]:
        cursor = self.connection.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT c.media_id, c.checkpoint_key, c.payload, c.updated_at, m.filename "
                "FROM agent_checkpoints c JOIN media_files m ON m.id = c.media_id "
                "WHERE m.user_id = %s AND c.checkpoint_key LIKE %s "
                "ORDER BY c.updated_at DESC, c.media_id DESC, c.checkpoint_key DESC LIMIT %s OFFSET %s",
                (user_id, "goal:%:result", limit, offset),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_media_analysis_history(
        self,
        user_id: int,
        media_id: int,
        limit: int,
        offset: int,
    ) -> list[dict]:
        cursor = self.connection.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT c.media_id, c.checkpoint_key, c.payload, "
                "c.updated_at, m.filename "
                "FROM agent_checkpoints c "
                "JOIN media_files m ON m.id = c.media_id "
                "WHERE m.user_id = %s "
                "AND c.media_id = %s "
                "AND c.checkpoint_key LIKE %s "
                "ORDER BY c.updated_at DESC, c.checkpoint_key DESC "
                "LIMIT %s OFFSET %s",
                (user_id, media_id, "goal:%:result", limit, offset),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def get_context_payload(self, media_id: int) -> str | None:
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                "SELECT payload FROM agent_checkpoints "
                "WHERE media_id = %s AND checkpoint_key = 'media:context'",
                (media_id,),
            )
            row = cursor.fetchone()
            return row[0] if row else None
        finally:
            cursor.close()

    def get_checkpoint_payload(self, media_id: int, checkpoint_key: str) -> str | None:
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                "SELECT payload FROM agent_checkpoints WHERE media_id = %s AND checkpoint_key = %s",
                (media_id, checkpoint_key),
            )
            row = cursor.fetchone()
            return row[0] if row else None
        finally:
            cursor.close()

    def get_checkpoint_stage(self, media_id: int, checkpoint_key: str) -> str | None:
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                "SELECT stage FROM agent_checkpoints WHERE media_id = %s AND checkpoint_key = %s",
                (media_id, checkpoint_key),
            )
            row = cursor.fetchone()
            return row[0] if row else None
        finally:
            cursor.close()

    def upsert_checkpoint(self, media_id: int, checkpoint_key: str, stage: str, payload: str,
                          stage_checkpoint_key: str | None = None) -> None:
        cursor = self.connection.cursor()
        try:
            sql = ("INSERT INTO agent_checkpoints(media_id, checkpoint_key, stage, payload) "
                   "VALUES(%s, %s, %s, %s) ON DUPLICATE KEY UPDATE "
                   "stage = VALUES(stage), payload = VALUES(payload), updated_at = CURRENT_TIMESTAMP(3)")
            cursor.execute(sql, (media_id, checkpoint_key, stage, payload))
            if stage_checkpoint_key is not None:
                cursor.execute(sql, (media_id, stage_checkpoint_key, stage, None))
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def delete_checkpoint(self, media_id: int, checkpoint_key: str) -> None:
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                "DELETE FROM agent_checkpoints WHERE media_id = %s AND checkpoint_key = %s",
                (media_id, checkpoint_key),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()


    def delete_checkpoints(self, media_id: int) -> None:
        cursor = self.connection.cursor()
        try:
            cursor.execute("DELETE FROM agent_checkpoints WHERE media_id = %s", (media_id,))
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def close(self) -> None:
        self.connection.close()


def get_media_repository() -> Callable[[], MysqlMediaRepository]:
    return MysqlMediaRepository


class MysqlFailedTaskRepository:
    VIEW_COLUMNS = ("id, media_id, action, mode, user_goal, attempt_count, error_type, "
                    "error_message, status, created_at, updated_at")

    def __init__(self) -> None:
        self.connection = connect_mysql()

    def record_failure(self, message: dict | None, attempt: int, error: BaseException) -> None:
        """Write a sanitized ledger row even when a poison message lacks fields."""
        def column(value, fallback, limit):
            text = value if isinstance(value, str) and value.strip() else fallback
            # Java column limits count UTF-16 units. Keep valid Unicode if the
            # boundary falls in a surrogate pair so mysql-connector can encode it.
            return text.encode("utf-16-le", errors="replace")[:limit * 2].decode("utf-16-le", errors="ignore")

        message = message if isinstance(message, dict) else {}
        root, seen = error, set()
        for _ in range(16):
            if root is None:
                break
            seen.add(id(root))
            cause = root.__cause__ or (None if root.__suppress_context__ else root.__context__)
            if cause is None or id(cause) in seen:
                break
            root = cause
        description = str(root) if root is not None else None
        if description is not None:
            description = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}", r"\1****", description)
            description = re.sub(r"(?i)((?:api[-_ ]?key|token|secret)\s*[=:]\s*)[^\s,;]{8,}",
                                 r"\1****", description)
            description = re.sub(r"(?i)sk-[A-Za-z0-9_-]{16,}", "****", description)
            description = column(description, "", 1000)
        mode = message.get("mode")
        mode = mode.strip().upper() if isinstance(mode, str) else "GENERAL"
        if mode not in ("GENERAL", "LEARNING", "REVIEW", "CREATION"):
            mode = "GENERAL"
        media_id = message.get("mediaId")
        media_id = media_id if type(media_id) is int and -(2**63) <= media_id < 2**63 else -1
        now = datetime.now()
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                "INSERT INTO failed_analysis_tasks (media_id, action, mode, content_hash, user_goal, "
                "attempt_count, error_type, error_message, status, created_at, updated_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (media_id, column(message.get("action"), "UNKNOWN", 32), mode,
                 column(message.get("contentHash"), "unknown", 128),
                 column(message.get("userGoal"), "(消息缺少分析目标)", 500), int(attempt),
                 column(type(root).__name__ if root is not None else None, "UnknownError", 128),
                 description, "FAILED", now, now),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def latest(self) -> list[dict]:
        cursor = self.connection.cursor(dictionary=True)
        try:
            cursor.execute(f"SELECT {self.VIEW_COLUMNS} FROM failed_analysis_tasks ORDER BY id DESC LIMIT 100")
            return cursor.fetchall()
        finally:
            cursor.close()

    def get_by_id(self, task_id: int) -> dict | None:
        cursor = self.connection.cursor(dictionary=True)
        try:
            cursor.execute(
                f"SELECT {self.VIEW_COLUMNS}, content_hash FROM failed_analysis_tasks WHERE id = %s LIMIT 1",
                (task_id,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def mark_requeued(self, task_id: int) -> bool:
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                "UPDATE failed_analysis_tasks SET status = 'REQUEUED', updated_at = %s WHERE id = %s",
                (datetime.now(), task_id),
            )
            updated = cursor.rowcount == 1
            self.connection.commit()
            return updated
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def close(self) -> None:
        self.connection.close()


def get_failed_task_repository() -> Callable[[], MysqlFailedTaskRepository]:
    return MysqlFailedTaskRepository
