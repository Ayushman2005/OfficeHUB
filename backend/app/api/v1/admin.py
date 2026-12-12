"""Protected administration panel APIs (privacy-isolated: zero access to private user document blobs/contents)."""

from __future__ import annotations

import uuid
from datetime import timedelta

import psutil
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.database import get_db, utcnow
from app.core.exceptions import NotFoundError, ValidationError
from app.models.admin import AuditLog, Feedback
from app.models.ai import AIMessage
from app.models.files import ProcessingJob, ToolConfig, UploadedFile
from app.models.user import User

router = APIRouter(prefix="/admin", tags=["Administration"])


class AdminUserUpdate(BaseModel):
    is_active: bool | None = None
    role: str | None = Field(default=None, pattern="^(user|admin)$")


class AdminToolConfigUpdate(BaseModel):
    is_enabled: bool | None = None
    max_file_size_mb: int | None = Field(default=None, ge=1, le=2048)
    guest_allowed: bool | None = None
    experimental: bool | None = None
    limitation_note: str | None = None


class AdminFeedbackUpdate(BaseModel):
    status: str = Field(pattern="^(open|reviewed|resolved)$")


@router.get("/overview")
async def admin_overview(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    total_users = (await db.execute(select(func.count(User.id)))).scalar_one()
    active_users = (await db.execute(select(func.count(User.id)).where(User.is_active.is_(True)))).scalar_one()
    total_files = (await db.execute(select(func.count(UploadedFile.id)))).scalar_one()
    storage_bytes = (
        await db.execute(select(func.coalesce(func.sum(UploadedFile.size_bytes), 0)).where(UploadedFile.deleted_at.is_(None)))
    ).scalar_one()

    total_jobs = (await db.execute(select(func.count(ProcessingJob.id)))).scalar_one()
    completed_jobs = (
        await db.execute(select(func.count(ProcessingJob.id)).where(ProcessingJob.status == "completed"))
    ).scalar_one()
    failed_jobs = (
        await db.execute(select(func.count(ProcessingJob.id)).where(ProcessingJob.status == "failed"))
    ).scalar_one()
    jobs_24h = (
        await db.execute(
            select(func.count(ProcessingJob.id)).where(ProcessingJob.created_at >= utcnow() - timedelta(hours=24))
        )
    ).scalar_one()

    popular_rows = (
        await db.execute(
            select(ProcessingJob.tool_slug, func.count(ProcessingJob.id).label("cnt"))
            .group_by(ProcessingJob.tool_slug)
            .order_by(func.count(ProcessingJob.id).desc())
            .limit(8)
        )
    ).all()

    ai_tokens = (
        await db.execute(
            select(
                func.coalesce(func.sum(AIMessage.prompt_tokens), 0),
                func.coalesce(func.sum(AIMessage.completion_tokens), 0),
                func.count(AIMessage.id),
            )
        )
    ).one()

    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(".")

    return {
        "total_users": int(total_users),
        "active_users": int(active_users),
        "total_processed_files": int(total_files),
        "storage_consumption_bytes": int(storage_bytes),
        "total_jobs": int(total_jobs),
        "completed_jobs": int(completed_jobs),
        "failed_jobs": int(failed_jobs),
        "success_rate_percent": round((completed_jobs / total_jobs) * 100, 1) if total_jobs else 100.0,
        "api_jobs_24h": int(jobs_24h),
        "popular_tools": [{"tool_slug": slug, "count": int(cnt)} for slug, cnt in popular_rows],
        "ai_usage": {
            "prompt_tokens": int(ai_tokens[0] or 0),
            "completion_tokens": int(ai_tokens[1] or 0),
            "messages_count": int(ai_tokens[2] or 0),
        },
        "server_health": {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "memory_percent": mem.percent,
            "disk_percent": disk.percent,
        },
    }


@router.get("/users")
async def admin_list_users(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (await db.execute(select(User).order_by(User.created_at.desc()).limit(100))).scalars().all()
    return [
        {
            "id": str(u.id),
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "is_active": u.is_active,
            "email_verified": u.email_verified,
            "created_at": u.created_at.isoformat(),
        }
        for u in rows
    ]


@router.patch("/users/{user_id}")
async def admin_update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdate,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("User not found.")
    if user.id == admin.id and payload.is_active is False:
        raise ValidationError("Administrators cannot deactivate their own account.")
    if user.id == admin.id and payload.role is not None and payload.role != admin.role:
        raise ValidationError("Administrators cannot change their own role.")
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.role is not None:
        user.role = payload.role
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            event_type="admin.user_updated",
            target_type="user",
            target_id=str(user.id),
            metadata_json={"role": user.role, "is_active": user.is_active},
        )
    )
    await db.commit()
    return {"id": str(user.id), "role": user.role, "is_active": user.is_active}


@router.get("/tools")
async def admin_list_tools(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (await db.execute(select(ToolConfig).order_by(ToolConfig.category.asc(), ToolConfig.tool_slug.asc()))).scalars().all()
    return [
        {
            "tool_slug": r.tool_slug,
            "category": r.category,
            "display_name": r.display_name,
            "is_enabled": r.is_enabled,
            "max_file_size_mb": r.max_file_size_mb,
            "guest_allowed": r.guest_allowed,
            "experimental": r.experimental,
            "limitation_note": r.limitation_note,
        }
        for r in rows
    ]


@router.patch("/tools/{tool_slug}")
async def admin_update_tool(
    tool_slug: str,
    payload: AdminToolConfigUpdate,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cfg = (await db.execute(select(ToolConfig).where(ToolConfig.tool_slug == tool_slug))).scalar_one_or_none()
    if not cfg:
        raise NotFoundError("Tool configuration not found.")
    for field in ("is_enabled", "max_file_size_mb", "guest_allowed", "experimental", "limitation_note"):
        val = getattr(payload, field)
        if val is not None:
            setattr(cfg, field, val)
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            event_type="admin.tool_updated",
            target_type="tool_config",
            target_id=tool_slug,
            metadata_json={"is_enabled": cfg.is_enabled, "max_file_size_mb": cfg.max_file_size_mb},
        )
    )
    await db.commit()
    return {"tool_slug": cfg.tool_slug, "is_enabled": cfg.is_enabled, "max_file_size_mb": cfg.max_file_size_mb}


@router.get("/failed-jobs")
async def admin_failed_jobs(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (
        await db.execute(
            select(ProcessingJob)
            .where(ProcessingJob.status == "failed")
            .order_by(ProcessingJob.created_at.desc())
            .limit(40)
        )
    ).scalars().all()
    return [
        {
            "id": str(j.id),
            "tool_slug": j.tool_slug,
            "error_code": j.error_code,
            "error_message": j.error_message,
            "created_at": j.created_at.isoformat(),
        }
        for j in rows
    ]


@router.get("/logs")
async def admin_system_logs(
    limit: int = Query(default=50, ge=1, le=200),
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (
        await db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    ).scalars().all()
    return [
        {
            "id": str(log_item.id),
            "event_type": log_item.event_type,
            "target_type": log_item.target_type,
            "target_id": log_item.target_id,
            "metadata": log_item.metadata_json,
            "created_at": log_item.created_at.isoformat(),
        }
        for log_item in rows
    ]


@router.get("/feedback")
async def admin_list_feedback(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (await db.execute(select(Feedback).order_by(Feedback.created_at.desc()).limit(50))).scalars().all()
    return [
        {
            "id": str(f.id),
            "category": f.category,
            "tool_slug": f.tool_slug,
            "rating": f.rating,
            "message": f.message,
            "status": f.status,
            "created_at": f.created_at.isoformat(),
        }
        for f in rows
    ]


@router.patch("/feedback/{feedback_id}")
async def admin_update_feedback(
    feedback_id: uuid.UUID,
    payload: AdminFeedbackUpdate,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    fb = (await db.execute(select(Feedback).where(Feedback.id == feedback_id))).scalar_one_or_none()
    if not fb:
        raise NotFoundError("Feedback record not found.")
    fb.status = payload.status
    await db.commit()
    return {"id": str(fb.id), "status": fb.status}
