import base64
import hashlib
import os
import re
import secrets
from collections.abc import Callable
from pathlib import Path

from dotenv import load_dotenv

from .auth import AuthError


def _bearer_token(authorization: str | None) -> str:
    if authorization is None or not authorization.startswith("Bearer "):
        raise AuthError(401, 40100, "请先登录")
    token = authorization[len("Bearer "):].strip()
    if len(token) < 32:
        raise AuthError(401, 40100, "无效的登录凭证")
    return token


def _session_key(token: str) -> str:
    digest = hashlib.sha256(token.encode("utf-8")).digest()
    return "auth:session:" + base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


class RedisSessionStore:
    def __init__(self) -> None:
        import redis

        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        self.client = redis.Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            db=int(os.getenv("REDIS_DATABASE", "0")),
            password=os.getenv("REDIS_PASSWORD") or None,
            socket_connect_timeout=3,
            socket_timeout=3,
            decode_responses=True,
        )

    def login_attempt_allowed(self, username: str) -> bool:
        key = f"auth:login-failures:{username}"
        value = self.client.get(key)
        if value is None:
            return True
        if re.fullmatch(r"[+-]?\d+", value) is None:
            self.client.delete(key)
            return True
        return int(value) < 8

    def record_login_failure(self, username: str) -> None:
        key = f"auth:login-failures:{username}"
        if self.client.incr(key) == 1:
            self.client.expire(key, 600)

    def clear_login_failures(self, username: str) -> None:
        self.client.delete(f"auth:login-failures:{username}")

    def create_session(self, user_id: int) -> str:
        token = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
        self.client.set(_session_key(token), str(user_id), ex=24 * 60 * 60)
        return token

    def resolve_user(self, authorization: str | None) -> int:
        user_id = self.client.get(_session_key(_bearer_token(authorization)))
        if user_id is None:
            raise AuthError(401, 40100, "登录状态已失效")
        return int(user_id)

    def revoke_session(self, authorization: str | None) -> None:
        self.client.delete(_session_key(_bearer_token(authorization)))

    def close(self) -> None:
        self.client.close()


def get_session_store() -> Callable[[], RedisSessionStore]:
    return RedisSessionStore
