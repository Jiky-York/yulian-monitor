import os
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from passlib.context import CryptContext
from database import get_db
from models.user import User, UserRole
from models.article import Article
from auth.dependencies import require_admin
from config import get_settings
from schemas import (
    UserOut,
    UserUpdate,
    StatsResponse,
    AdminResetPasswordRequest,
    SystemSettingsOut,
    SystemSettingsUpdate,
)
from utils.datetime_utils import beijing_time_24h_ago_str

router = APIRouter(prefix="/api/admin", tags=["admin"])
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


@router.get("/users", response_model=list[UserOut])
async def list_users(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    result = await db.execute(select(User).order_by(User.id))
    return result.scalars().all()


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int,
    body: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.role is not None:
        try:
            user.role = UserRole(body.role)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid role")
    return user


@router.delete("/users/{user_id}", status_code=204)
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(require_admin),
):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == current_admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    await db.delete(user)


@router.post("/users/{user_id}/reset-password", status_code=204)
async def reset_user_password(
    user_id: int,
    body: AdminResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    if len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user.hashed_password = pwd_context.hash(body.new_password)


@router.get("/stats", response_model=StatsResponse)
async def get_stats(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    total = (await db.execute(select(func.count()).select_from(Article))).scalar()
    passed = (await db.execute(select(func.count()).select_from(Article).where(Article.ai_passed == True))).scalar()
    filtered = total - passed

    # Platform breakdown
    platform_rows = (await db.execute(
        select(Article.platform, func.count()).group_by(Article.platform)
    )).all()
    platform_counts = {r[0]: r[1] for r in platform_rows}

    # Keyword breakdown
    keyword_rows = (await db.execute(
        select(Article.keyword, func.count()).group_by(Article.keyword).limit(10)
    )).all()
    keyword_counts = {r[0]: r[1] for r in keyword_rows}

    # Last 24h
    since = beijing_time_24h_ago_str()
    recent_24h = (await db.execute(
        select(func.count()).select_from(Article).where(Article.crawl_time >= since)
    )).scalar()

    return StatsResponse(
        total_articles=total,
        ai_passed=passed,
        ai_filtered=filtered,
        platform_counts=platform_counts,
        keyword_counts=keyword_counts,
        recent_24h=recent_24h,
    )


@router.get("/settings", response_model=SystemSettingsOut)
async def get_system_settings(_: User = Depends(require_admin)):
    settings = get_settings()
    return SystemSettingsOut(
        jwt_algorithm=settings.jwt_algorithm,
        jwt_expire_minutes=settings.jwt_expire_minutes,
        ai_base_url=settings.ai_base_url,
        ai_model=settings.ai_model,
        ai_backup_models=settings.ai_backup_models,
        log_level=settings.log_level,
        cors_origins=settings.cors_origins,
        has_ai_api_key=bool(settings.ai_api_key),
    )


@router.patch("/settings", response_model=SystemSettingsOut)
async def update_system_settings(
    body: SystemSettingsUpdate,
    _: User = Depends(require_admin),
):
    settings = get_settings()

    if body.jwt_expire_minutes is not None:
        if body.jwt_expire_minutes <= 0:
            raise HTTPException(status_code=400, detail="jwt_expire_minutes must be positive")
        settings.jwt_expire_minutes = body.jwt_expire_minutes
        os.environ["JWT_EXPIRE_MINUTES"] = str(body.jwt_expire_minutes)

    if body.ai_base_url is not None:
        settings.ai_base_url = body.ai_base_url.strip()
        if not settings.ai_base_url:
            raise HTTPException(status_code=400, detail="ai_base_url cannot be empty")
        os.environ["AI_BASE_URL"] = settings.ai_base_url

    if body.ai_model is not None:
        settings.ai_model = body.ai_model.strip()
        if not settings.ai_model:
            raise HTTPException(status_code=400, detail="ai_model cannot be empty")
        os.environ["AI_MODEL"] = settings.ai_model

    if body.ai_backup_models is not None:
        raw = body.ai_backup_models.strip()
        try:
            parsed = json.loads(raw)
            if not isinstance(parsed, list):
                raise ValueError("ai_backup_models must be a JSON array")
            for idx, item in enumerate(parsed):
                if not isinstance(item, dict):
                    raise ValueError(f"backup model #{idx + 1} must be an object")
                for required_key in ("base_url", "api_key", "model"):
                    value = item.get(required_key)
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError(
                            f"backup model #{idx + 1} missing required field: {required_key}"
                        )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid ai_backup_models: {exc}")

        settings.ai_backup_models = raw
        os.environ["AI_BACKUP_MODELS"] = raw

    if body.log_level is not None:
        settings.log_level = body.log_level.strip().upper()
        if not settings.log_level:
            raise HTTPException(status_code=400, detail="log_level cannot be empty")
        os.environ["LOG_LEVEL"] = settings.log_level

    if body.cors_origins is not None:
        settings.cors_origins = body.cors_origins.strip()
        if not settings.cors_origins:
            raise HTTPException(status_code=400, detail="cors_origins cannot be empty")
        os.environ["CORS_ORIGINS"] = settings.cors_origins

    return SystemSettingsOut(
        jwt_algorithm=settings.jwt_algorithm,
        jwt_expire_minutes=settings.jwt_expire_minutes,
        ai_base_url=settings.ai_base_url,
        ai_model=settings.ai_model,
        ai_backup_models=settings.ai_backup_models,
        log_level=settings.log_level,
        cors_origins=settings.cors_origins,
        has_ai_api_key=bool(settings.ai_api_key),
    )
