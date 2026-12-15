"""CRUD пользователей этого приложения (admin)."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import JWTPayload, hash_password, require_admin
from app.db.database import get_db
from app.models import User

router = APIRouter(prefix="/api/users", tags=["users"])

Role = Literal["admin", "accountant"]


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str
    role: Role
    password: str


class UserUpdate(BaseModel):
    full_name: str | None = None
    email: EmailStr | None = None
    role: Role | None = None
    password: str | None = None


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


@router.get("/", response_model=list[UserOut])
async def list_users(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    result = await db.execute(select(User).order_by(User.full_name))
    return result.scalars().all()


@router.post("/", response_model=UserOut, status_code=201)
async def create_user(
    body: UserCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Пароль — минимум 6 символов")

    user = User(
        email=body.email,
        full_name=body.full_name,
        role=body.role,
        hashed_password=hash_password(body.password),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Пользователь с таким email уже существует")
    await db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    if body.full_name is not None:
        user.full_name = body.full_name
    if body.email is not None:
        user.email = body.email
    if body.role is not None:
        user.role = body.role
    if body.password:
        if len(body.password) < 6:
            raise HTTPException(status_code=400, detail="Пароль — минимум 6 символов")
        user.hashed_password = hash_password(body.password)
    user.updated_at = datetime.utcnow()

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Пользователь с таким email уже существует")
    await db.refresh(user)
    return user


@router.delete("/{user_id}", response_model=UserOut)
async def deactivate_user(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current: JWTPayload = Depends(require_admin),
):
    if str(user_id) == current.sub:
        raise HTTPException(status_code=400, detail="Нельзя деактивировать себя")
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    user.is_active = False
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/{user_id}/activate", response_model=UserOut)
async def activate_user(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    user.is_active = True
    await db.commit()
    await db.refresh(user)
    return user


class ResetPasswordOut(BaseModel):
    temp_password: str


@router.post("/{user_id}/reset-password", response_model=ResetPasswordOut)
async def reset_password(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    """Сгенерировать пользователю временный пароль (когда он забыл свой).
    Возвращается один раз — admin передаёт его пользователю, тот меняет
    через «Сменить пароль». Заменяет ручной UPDATE в БД, которым раньше
    приходилось чинить протухший bootstrap-пароль."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    temp = secrets.token_urlsafe(9)
    user.hashed_password = hash_password(temp)
    user.updated_at = datetime.utcnow()
    await db.commit()
    return ResetPasswordOut(temp_password=temp)
