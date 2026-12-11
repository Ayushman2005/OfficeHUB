"""User profile, preferences, favorites, history, and dashboard metrics endpoints."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, get_optional_actor, require_user
from app.core.database import get_db, utcnow
from app.core.exceptions import NotFoundError
from app.models.files import ProcessingHistory, UploadedFile
from app.models.user import FavoriteTool, User, UserPreferences
from app.schemas.auth import UserOut, UserPreferencesOut, UserPreferencesUpdate, UserProfileUpdate
from app.schemas.jobs import FavoriteToggleRequest, ProcessingHistoryOut
from app.services.tool_catalog import TOOL_BY_SLUG

router = APIRouter(prefix="/users", tags=["Users"])


@router.patch("/profile", response_model=UserOut)
async def update_profile(
    payload: UserProfileUpdate,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    user.full_name = payload.full_name.strip()
    if payload.avatar_url is not None:
        user.avatar_url = payload.avatar_url.strip() or None
    await db.commit()
    await db.refresh(user)
    prefs = (await db.execute(select(UserPreferences).where(UserPreferences.user_id == user.id))).scalar_one_or_none()
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        role=user.role,
        auth_provider=user.auth_provider,
        email_verified=user.email_verified,
        is_active=user.is_active,
        storage_used_bytes=user.storage_used_bytes,
        created_at=user.created_at,
        preferences=UserPreferencesOut(
            theme=prefs.theme,
            ai_consent_granted=prefs.ai_consent_granted,
            default_ai_provider=prefs.default_ai_provider,
            retention_minutes=prefs.retention_minutes,
            extra_settings=prefs.extra_settings,
        )
        if prefs
        else None,
    )


@router.patch("/preferences", response_model=UserPreferencesOut)
async def update_preferences(
    payload: UserPreferencesUpdate,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> UserPreferencesOut:
    prefs = (await db.execute(select(UserPreferences).where(UserPreferences.user_id == user.id))).scalar_one_or_none()
    if prefs is None:
        prefs = UserPreferences(user_id=user.id)
        db.add(prefs)
    if payload.theme is not None:
        prefs.theme = payload.theme
    if payload.ai_consent_granted is not None:
        prefs.ai_consent_granted = payload.ai_consent_granted
    if payload.default_ai_provider is not None:
        prefs.default_ai_provider = payload.default_ai_provider
    if payload.retention_minutes is not None:
        prefs.retention_minutes = payload.retention_minutes
    if payload.extra_settings is not None:
        prefs.extra_settings = {**prefs.extra_settings, **payload.extra_settings}
    await db.commit()
    await db.refresh(prefs)
    return UserPreferencesOut(
        theme=prefs.theme,
        ai_consent_granted=prefs.ai_consent_granted,
        default_ai_provider=prefs.default_ai_provider,
        retention_minutes=prefs.retention_minutes,
        extra_settings=prefs.extra_settings,
    )


@router.get("/favorites")
async def list_favorites(
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> list[str]:
    if not actor.user:
        return []
    rows = (
        await db.execute(
            select(FavoriteTool.tool_slug)
            .where(FavoriteTool.user_id == actor.user.id)
            .order_by(FavoriteTool.sort_order.asc(), FavoriteTool.created_at.asc())
        )
    ).scalars().all()
    return list(rows)


@router.post("/favorites/toggle")
async def toggle_favorite(
    payload: FavoriteToggleRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    if payload.tool_slug not in TOOL_BY_SLUG:
        raise NotFoundError(f"Unknown tool '{payload.tool_slug}'.")
    existing = (
        await db.execute(
            select(FavoriteTool).where(FavoriteTool.user_id == user.id, FavoriteTool.tool_slug == payload.tool_slug)
        )
    ).scalar_one_or_none()
    if existing:
        await db.delete(existing)
        await db.commit()
        return {"tool_slug": payload.tool_slug, "favorited": False}
    db.add(FavoriteTool(user_id=user.id, tool_slug=payload.tool_slug))
    await db.commit()
    return {"tool_slug": payload.tool_slug, "favorited": True}


@router.get("/history", response_model=list[ProcessingHistoryOut])
async def get_history(
    limit: int = Query(default=25, ge=1, le=100),
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProcessingHistory]:
    rows = (
        await db.execute(
            select(ProcessingHistory)
            .where(ProcessingHistory.user_id == user.id)
            .order_by(ProcessingHistory.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return list(rows)


@router.get("/dashboard-summary")
async def get_dashboard_summary(
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    if not actor.user:
        return {
            "active_storage_bytes": 0,
            "total_jobs": 0,
            "recent_files": [],
            "activity_chart": [],
            "frequent_tools": [],
        }

    uid = actor.user.id
    storage_sum = (
        await db.execute(
            select(func.coalesce(func.sum(UploadedFile.size_bytes), 0)).where(
                UploadedFile.user_id == uid, UploadedFile.deleted_at.is_(None)
            )
        )
    ).scalar_one()

    recent_files = (
        await db.execute(
            select(UploadedFile)
            .where(UploadedFile.user_id == uid, UploadedFile.deleted_at.is_(None), UploadedFile.expires_at > utcnow())
            .order_by(UploadedFile.created_at.desc())
            .limit(8)
        )
    ).scalars().all()

    history_rows = (
        await db.execute(
            select(ProcessingHistory)
            .where(
                ProcessingHistory.user_id == uid,
                ProcessingHistory.created_at >= utcnow() - timedelta(days=7),
            )
            .order_by(ProcessingHistory.created_at.asc())
        )
    ).scalars().all()

    by_day: dict[str, int] = {}
    tool_counts: dict[str, int] = {}
    for row in history_rows:
        day_key = row.created_at.strftime("%b %d")
        by_day[day_key] = by_day.get(day_key, 0) + 1
        tool_counts[row.tool_slug] = tool_counts.get(row.tool_slug, 0) + 1

    frequent = sorted(tool_counts.items(), key=lambda kv: kv[1], reverse=True)[:5]

    return {
        "active_storage_bytes": int(storage_sum or 0),
        "total_jobs": len(history_rows),
        "recent_files": [
            {
                "id": str(f.id),
                "original_filename": f.original_filename,
                "mime_type": f.mime_type,
                "size_bytes": f.size_bytes,
                "is_output": f.is_output,
                "expires_at": f.expires_at.isoformat(),
                "created_at": f.created_at.isoformat(),
            }
            for f in recent_files
        ],
        "activity_chart": [{"day": day, "jobs": cnt} for day, cnt in by_day.items()],
        "frequent_tools": [{"tool_slug": slug, "count": cnt} for slug, cnt in frequent],
    }
