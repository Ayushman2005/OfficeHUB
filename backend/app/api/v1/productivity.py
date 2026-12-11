"""Personal productivity workspace APIs: tasks/planner, notes/sticky notes, expenses, and feedback."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, get_optional_actor, require_user
from app.core.database import get_db
from app.core.exceptions import NotFoundError
from app.models.admin import Feedback
from app.models.user import User
from app.models.workspace import Expense, Note, Task

router = APIRouter(prefix="/productivity", tags=["Productivity Workspace"])


class NoteCreate(BaseModel):
    title: str = Field(default="Untitled Note", max_length=160)
    content: str = Field(default="")
    kind: str = Field(default="note", pattern="^(note|sticky)$")
    color: str = Field(default="default", max_length=24)
    is_pinned: bool = False
    tags: list[str] = Field(default_factory=list)


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    content: str | None = None
    color: str | None = Field(default=None, max_length=24)
    is_pinned: bool | None = None
    tags: list[str] | None = None


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    status: str = Field(default="todo", pattern="^(todo|in_progress|done)$")
    priority: str = Field(default="medium", pattern="^(low|medium|high)$")
    due_at: datetime | None = None
    planner_date: date | None = None
    planner_slot: str | None = Field(default=None, max_length=32)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    status: str | None = Field(default=None, pattern="^(todo|in_progress|done)$")
    priority: str | None = Field(default=None, pattern="^(low|medium|high)$")
    due_at: datetime | None = None
    planner_date: date | None = None
    planner_slot: str | None = Field(default=None, max_length=32)


class ExpenseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    category: str = Field(default="General", max_length=48)
    amount: Decimal = Field(gt=0)
    currency: str = Field(default="USD", max_length=8)
    expense_date: date
    notes: str = ""


class FeedbackCreate(BaseModel):
    category: str = Field(default="general", max_length=32)
    tool_slug: str | None = Field(default=None, max_length=64)
    rating: int = Field(default=5, ge=1, le=5)
    message: str = Field(min_length=3, max_length=2000)


# --- Notes & Sticky Notes ---
@router.get("/notes")
async def list_notes(
    kind: str | None = Query(default=None),
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    stmt = select(Note).where(Note.user_id == user.id)
    if kind in ("note", "sticky"):
        stmt = stmt.where(Note.kind == kind)
    rows = (await db.execute(stmt.order_by(Note.is_pinned.desc(), Note.updated_at.desc()))).scalars().all()
    return [
        {
            "id": str(n.id),
            "title": n.title,
            "content": n.content,
            "kind": n.kind,
            "color": n.color,
            "is_pinned": n.is_pinned,
            "tags": n.tags,
            "updated_at": n.updated_at.isoformat(),
        }
        for n in rows
    ]


@router.post("/notes", status_code=201)
async def create_note(
    payload: NoteCreate,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    note = Note(
        user_id=user.id,
        title=payload.title,
        content=payload.content,
        kind=payload.kind,
        color=payload.color,
        is_pinned=payload.is_pinned,
        tags=payload.tags,
    )
    db.add(note)
    await db.commit()
    await db.refresh(note)
    return {
        "id": str(note.id),
        "title": note.title,
        "content": note.content,
        "kind": note.kind,
        "color": note.color,
        "is_pinned": note.is_pinned,
        "tags": note.tags,
        "updated_at": note.updated_at.isoformat(),
    }


@router.patch("/notes/{note_id}")
async def update_note(
    note_id: uuid.UUID,
    payload: NoteUpdate,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    note = (await db.execute(select(Note).where(Note.id == note_id, Note.user_id == user.id))).scalar_one_or_none()
    if not note:
        raise NotFoundError("Note not found.")
    for field in ("title", "content", "color", "is_pinned", "tags"):
        val = getattr(payload, field)
        if val is not None:
            setattr(note, field, val)
    await db.commit()
    await db.refresh(note)
    return {"id": str(note.id), "title": note.title, "content": note.content, "is_pinned": note.is_pinned}


@router.delete("/notes/{note_id}")
async def delete_note(
    note_id: uuid.UUID,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    note = (await db.execute(select(Note).where(Note.id == note_id, Note.user_id == user.id))).scalar_one_or_none()
    if not note:
        raise NotFoundError("Note not found.")
    await db.delete(note)
    await db.commit()
    return {"status": "deleted"}


# --- Tasks / Daily Planner / Calendar ---
@router.get("/tasks")
async def list_tasks(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (
        await db.execute(select(Task).where(Task.user_id == user.id).order_by(Task.created_at.desc()))
    ).scalars().all()
    return [
        {
            "id": str(t.id),
            "title": t.title,
            "description": t.description,
            "status": t.status,
            "priority": t.priority,
            "due_at": t.due_at.isoformat() if t.due_at else None,
            "planner_date": t.planner_date.isoformat() if t.planner_date else None,
            "planner_slot": t.planner_slot,
            "created_at": t.created_at.isoformat(),
        }
        for t in rows
    ]


@router.post("/tasks", status_code=201)
async def create_task(
    payload: TaskCreate,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    task = Task(
        user_id=user.id,
        title=payload.title,
        description=payload.description,
        status=payload.status,
        priority=payload.priority,
        due_at=payload.due_at,
        planner_date=payload.planner_date,
        planner_slot=payload.planner_slot,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return {
        "id": str(task.id),
        "title": task.title,
        "status": task.status,
        "priority": task.priority,
        "planner_date": task.planner_date.isoformat() if task.planner_date else None,
        "planner_slot": task.planner_slot,
    }


@router.patch("/tasks/{task_id}")
async def update_task(
    task_id: uuid.UUID,
    payload: TaskUpdate,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    task = (await db.execute(select(Task).where(Task.id == task_id, Task.user_id == user.id))).scalar_one_or_none()
    if not task:
        raise NotFoundError("Task not found.")
    for field in ("title", "description", "status", "priority", "due_at", "planner_date", "planner_slot"):
        val = getattr(payload, field)
        if val is not None:
            setattr(task, field, val)
    await db.commit()
    return {"id": str(task.id), "status": task.status, "title": task.title}


@router.delete("/tasks/{task_id}")
async def delete_task(
    task_id: uuid.UUID,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    task = (await db.execute(select(Task).where(Task.id == task_id, Task.user_id == user.id))).scalar_one_or_none()
    if not task:
        raise NotFoundError("Task not found.")
    await db.delete(task)
    await db.commit()
    return {"status": "deleted"}


# --- Expense Tracker ---
@router.get("/expenses")
async def list_expenses(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.execute(select(Expense).where(Expense.user_id == user.id).order_by(Expense.expense_date.desc()))
    ).scalars().all()
    by_category: dict[str, float] = {}
    total = 0.0
    items = []
    for e in rows:
        amt = float(e.amount)
        total += amt
        by_category[e.category] = by_category.get(e.category, 0.0) + amt
        items.append(
            {
                "id": str(e.id),
                "title": e.title,
                "category": e.category,
                "amount": amt,
                "currency": e.currency,
                "expense_date": e.expense_date.isoformat(),
                "notes": e.notes,
            }
        )
    return {
        "items": items,
        "total": round(total, 2),
        "by_category": [{"category": k, "total": round(v, 2)} for k, v in by_category.items()],
    }


@router.post("/expenses", status_code=201)
async def create_expense(
    payload: ExpenseCreate,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    exp = Expense(
        user_id=user.id,
        title=payload.title,
        category=payload.category,
        amount=payload.amount,
        currency=payload.currency,
        expense_date=payload.expense_date,
        notes=payload.notes,
    )
    db.add(exp)
    await db.commit()
    await db.refresh(exp)
    return {"id": str(exp.id), "title": exp.title, "amount": float(exp.amount)}


@router.delete("/expenses/{expense_id}")
async def delete_expense(
    expense_id: uuid.UUID,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    exp = (
        await db.execute(select(Expense).where(Expense.id == expense_id, Expense.user_id == user.id))
    ).scalar_one_or_none()
    if not exp:
        raise NotFoundError("Expense not found.")
    await db.delete(exp)
    await db.commit()
    return {"status": "deleted"}


# --- User Feedback ---
@router.post("/feedback", status_code=201)
async def submit_feedback(
    payload: FeedbackCreate,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    fb = Feedback(
        user_id=actor.user_id,
        category=payload.category,
        tool_slug=payload.tool_slug,
        rating=payload.rating,
        message=payload.message,
    )
    db.add(fb)
    await db.commit()
    return {"status": "submitted"}
