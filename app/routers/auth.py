"""Логин, обновление токена, смена пароля — свои, без обращения к другим сервисам."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import (
    JWTPayload,
    create_access_token,
    create_refresh_token,
    decode_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.db.database import get_db
from app.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    role: str
    name: str


class RefreshRequest(BaseModel):
    refresh_token: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


@router.post("/login", response_model=LoginResponse)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.email == form.username, User.is_active.is_(True)))
    user = result.scalar_one_or_none()
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Неверный email или пароль")

    return LoginResponse(
        access_token=create_access_token(user.id, user.role, user.email, user.full_name),
        refresh_token=create_refresh_token(user.id, user.role, user.email, user.full_name),
        role=user.role,
        name=user.full_name,
    )


@router.get("/me", response_model=JWTPayload)
async def me(user: Annotated[JWTPayload, Depends(get_current_user)]):
    return user


@router.post("/refresh", response_model=LoginResponse)
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    payload = decode_token(body.refresh_token, expected_type="refresh")
    result = await db.execute(select(User).where(User.id == payload["sub"], User.is_active.is_(True)))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="Пользователь не найден или деактивирован")

    return LoginResponse(
        access_token=create_access_token(user.id, user.role, user.email, user.full_name),
        refresh_token=create_refresh_token(user.id, user.role, user.email, user.full_name),
        role=user.role,
        name=user.full_name,
    )


@router.post("/change-password")
async def change_password(
    body: ChangePasswordRequest,
    current: Annotated[JWTPayload, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.id == current.sub))
    user = result.scalar_one_or_none()
    if not user or not verify_password(body.old_password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Текущий пароль неверен")
    if len(body.new_password) < 6:
        raise HTTPException(status_code=400, detail="Новый пароль — минимум 6 символов")

    user.hashed_password = hash_password(body.new_password)
    await db.commit()
    return {"ok": True}
