import base64
import hashlib
import re
import secrets
import time
from collections.abc import Callable
from typing import Protocol

from pydantic import BaseModel, field_validator


class RegisterRequest(BaseModel):
    username: str
    password: str
    nickname: str | None = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("账号不能为空")
        if not 3 <= len(value) <= 32:
            raise ValueError("账号需为 3-32 位")
        return value

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("密码不能为空")
        if len(value) > 128:
            raise ValueError("密码不能超过 128 位")
        if len(value) < 8:
            raise ValueError("密码需至少 8 位")
        return value

    @field_validator("nickname")
    @classmethod
    def validate_nickname(cls, value: str | None) -> str | None:
        if value is not None and len(value) > 50:
            raise ValueError("昵称不能超过 50 个字符")
        return value


class LoginRequest(BaseModel):
    username: str
    password: str

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("账号不能为空")
        if len(value) > 32:
            raise ValueError("账号不能超过 32 位")
        return value

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("密码不能为空")
        if len(value) > 128:
            raise ValueError("密码不能超过 128 位")
        return value


class DuplicateUserError(Exception):
    pass


class AuthError(Exception):
    def __init__(self, status_code: int, code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class UserRepository(Protocol):
    def username_exists(self, username: str) -> bool: ...

    def create_user(self, username: str, password_hash: str, nickname: str) -> int: ...

    def get_user_by_username(self, username: str) -> dict | None: ...

    def get_user_role(self, user_id: int) -> str | None: ...

    def update_password(self, user_id: int, password_hash: str) -> None: ...

    def close(self) -> None: ...


class SessionStore(Protocol):
    def login_attempt_allowed(self, username: str) -> bool: ...

    def record_login_failure(self, username: str) -> None: ...

    def clear_login_failures(self, username: str) -> None: ...

    def create_session(self, user_id: int) -> str: ...

    def resolve_user(self, authorization: str | None) -> int: ...

    def revoke_session(self, authorization: str | None) -> None: ...

    def close(self) -> None: ...


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 210_000, 32)
    salt_text = base64.b64encode(salt).decode("ascii").rstrip("=")
    derived_text = base64.b64encode(derived).decode("ascii").rstrip("=")
    return f"pbkdf2$210000${salt_text}${derived_text}"


def password_matches(raw_password: str, stored_password: str | None) -> bool:
    if stored_password is None:
        return False
    if not stored_password.startswith("pbkdf2$"):
        return secrets.compare_digest(raw_password.encode("utf-8"), stored_password.encode("utf-8"))
    try:
        prefix, iterations_text, salt_text, hash_text = stored_password.split("$")
        if prefix != "pbkdf2":
            return False
        iterations = int(iterations_text)
        salt = base64.b64decode(salt_text + "=" * (-len(salt_text) % 4), validate=True)
        expected = base64.b64decode(hash_text + "=" * (-len(hash_text) % 4), validate=True)
        actual = hashlib.pbkdf2_hmac("sha256", raw_password.encode("utf-8"), salt, iterations, len(expected))
        return secrets.compare_digest(actual, expected)
    except (ValueError, TypeError, OverflowError):
        return False


def register_user(request: RegisterRequest, repository: UserRepository) -> dict:
    username = request.username.strip()
    if re.fullmatch(r"[A-Za-z0-9_]{3,32}", username) is None:
        raise ValueError("账号需为 3-32 位字母、数字或下划线，密码需为 8-128 位")

    nickname = (request.nickname or "").strip()
    if len(nickname) > 50:
        raise ValueError("昵称不能超过 50 个字符")

    if repository.username_exists(username):
        raise DuplicateUserError("该账号已存在")

    if not nickname:
        nickname = f"用户{int(time.time() * 1000)}"
    user_id = repository.create_user(username, hash_password(request.password), nickname)
    return {
        "userInfo": {
            "id": user_id,
            "username": username,
            "nickname": nickname,
            "avatar": None,
            "role": "USER",
        },
        "token": None,
    }


def login_user(
    request: LoginRequest,
    repository_factory: Callable[[], UserRepository],
    session_store: SessionStore,
) -> dict:
    username = request.username.strip()
    if re.fullmatch(r"[A-Za-z0-9_]{3,32}", username) is None:
        raise AuthError(400, 40000, "请输入账号和密码")
    if not session_store.login_attempt_allowed(username):
        raise AuthError(429, 42900, "登录尝试过于频繁，请稍后再试")

    repository = repository_factory()
    try:
        user = repository.get_user_by_username(username)
        if user is None or not password_matches(request.password, user["password"]):
            session_store.record_login_failure(username)
            raise AuthError(401, 40100, "账号或密码错误")

        if not user["password"].startswith("pbkdf2$"):
            repository.update_password(user["id"], hash_password(request.password))
        session_store.clear_login_failures(username)
        token = session_store.create_session(user["id"])
        return {
            "userInfo": {
                "id": user["id"],
                "username": user["username"],
                "nickname": user["nickname"],
                "avatar": user["avatar"],
                "role": user["role"],
            },
            "token": token,
        }
    finally:
        repository.close()
