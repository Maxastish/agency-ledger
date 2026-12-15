"""
Собственная авторизация — JWT выдаётся и проверяется этим приложением.

До 01.09.2026 приложение проверяло JWT, выданный service-auth основной
платформы (общий секрет). Отказались от этого: домен основной платформы
закрыт HTTP Basic Auth поверх приложения, и завести роль accountant там
можно было только правкой чужого репозитория. Теперь пользователи, пароли
и роли — полностью в этой БД (см. app/models.py:User), секрет свой.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Annotated

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel

from app.config import get_settings

_bearer = HTTPBearer(auto_error=True)

ALLOWED_ROLES = {"admin", "accountant"}
ACCESS_TTL_HOURS = 8
REFRESH_TTL_DAYS = 30


class JWTPayload(BaseModel):
    sub: str
    role: str
    email: str
    name: str | None = None


@lru_cache(maxsize=1)
def _secret() -> str:
    return get_settings().jwt_secret_key


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode()[:72], hashed.encode())


def _make_token(payload: dict, expires_delta: timedelta, token_type: str) -> str:
    to_encode = {**payload, "type": token_type, "exp": datetime.now(timezone.utc) + expires_delta}
    return jwt.encode(to_encode, _secret(), algorithm="HS256")


def create_access_token(user_id: uuid.UUID, role: str, email: str, name: str) -> str:
    payload = {"sub": str(user_id), "role": role, "email": email, "name": name}
    return _make_token(payload, timedelta(hours=ACCESS_TTL_HOURS), "access")


def create_refresh_token(user_id: uuid.UUID, role: str, email: str, name: str) -> str:
    payload = {"sub": str(user_id), "role": role, "email": email, "name": name}
    return _make_token(payload, timedelta(days=REFRESH_TTL_DAYS), "refresh")


def decode_token(token: str, expected_type: str | None = None) -> dict:
    try:
        payload = jwt.decode(token, _secret(), algorithms=["HS256"])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if expected_type and payload.get("type") != expected_type:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный тип токена")
    return payload


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
) -> JWTPayload:
    payload = decode_token(credentials.credentials, expected_type="access")
    user = JWTPayload(**payload)
    if user.role not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Роль '{user.role}' не имеет доступа к этому приложению",
        )
    return user


def require_admin(
    user: Annotated[JWTPayload, Depends(get_current_user)],
) -> JWTPayload:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Требуется роль admin",
        )
    return user
