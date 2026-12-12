"""Multi-step reusable workflow CRUD and chained pipeline execution router."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, get_optional_actor, require_user
from app.api.v1.document import DOCUMENT_PROCESSORS
from app.api.v1.files import FILE_PROCESSORS
from app.api.v1.image import IMAGE_PROCESSORS
from app.api.v1.jobs import serialize_job
from app.api.v1.media import MEDIA_PROCESSORS
from app.api.v1.pdf import PDF_PROCESSORS
from app.api.v1.spreadsheet import SPREADSHEET_PROCESSORS
from app.core.database import get_db, utcnow
from app.core.exceptions import NotFoundError, ValidationError
from app.models.files import SavedWorkflow, UploadedFile
from app.models.user import User
from app.schemas.jobs import ProcessingJobOut
from app.services.job_service import JobCoordinator
from app.services.storage_service import StorageService
from app.utils.file_security import safe_join, sanitize_filename

router = APIRouter(prefix="/workflows", tags=["Workflows"])

ALL_PROCESSORS = {
    **PDF_PROCESSORS,
    **IMAGE_PROCESSORS,
    **DOCUMENT_PROCESSORS,
    **SPREADSHEET_PROCESSORS,
    **FILE_PROCESSORS,
    **MEDIA_PROCESSORS,
}


class WorkflowStep(BaseModel):
    tool_slug: str = Field(min_length=2, max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict)


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    steps: list[WorkflowStep] = Field(min_length=1, max_length=10)


class WorkflowUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    steps: list[WorkflowStep] | None = Field(default=None, min_length=1, max_length=10)


class WorkflowRunRequest(BaseModel):
    file_ids: list[uuid.UUID] = Field(min_length=1)
    steps: list[WorkflowStep] | None = None


def _build_chained_processor(steps: list[dict[str, Any]]):
    """Compose a sequential processor passing step i outputs directly as inputs to step i+1."""

    def _run(initial_inputs: list[Path], _params: dict[str, Any], progress) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as tmpdir:
            current_paths = list(initial_inputs)
            last_result: dict[str, Any] = {"outputs": [], "metadata": {}, "engine_used": "workflow"}
            total = len(steps)

            for idx, step in enumerate(steps):
                slug = str(step["tool_slug"])
                proc = ALL_PROCESSORS.get(slug)
                if not proc:
                    raise ValidationError(f"Unsupported workflow step '{slug}'.")
                step_params = dict(step.get("parameters") or {})

                def _step_cb(pct: int, msg: str, s_idx: int = idx, step_slug: str = slug) -> None:
                    overall = int(((s_idx + (pct / 100.0)) / total) * 95)
                    progress(overall, f"Step {s_idx + 1}/{total} ({step_slug}): {msg}")

                _step_cb(10, "Running")
                last_result = proc(current_paths, step_params, _step_cb)
                outputs = last_result.get("outputs", [])
                if idx < total - 1:
                    if not outputs:
                        raise ValidationError(f"Workflow step '{slug}' produced no output to pass to the next step.")
                    step_dir = Path(tmpdir) / f"step_{idx}"
                    step_dir.mkdir(parents=True, exist_ok=True)
                    next_paths: list[Path] = []
                    for o_idx, out in enumerate(outputs):
                        safe_out = sanitize_filename(str(out["filename"]))
                        out_path = safe_join(step_dir, f"{o_idx}_{safe_out}")
                        out_path.write_bytes(out["data"])
                        next_paths.append(out_path)
                    current_paths = next_paths

            return {
                "outputs": last_result.get("outputs", []),
                "metadata": {
                    **last_result.get("metadata", {}),
                    "workflow_steps_executed": [s["tool_slug"] for s in steps],
                },
                "engine_used": f"workflow({total}-steps)",
            }

    return _run


@router.get("/")
async def list_workflows(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (
        await db.execute(select(SavedWorkflow).where(SavedWorkflow.user_id == user.id).order_by(SavedWorkflow.updated_at.desc()))
    ).scalars().all()
    return [
        {
            "id": str(w.id),
            "name": w.name,
            "description": w.description,
            "steps": w.steps_json,
            "run_count": w.run_count,
            "last_run_at": w.last_run_at.isoformat() if w.last_run_at else None,
        }
        for w in rows
    ]


@router.post("/", status_code=201)
async def create_workflow(
    payload: WorkflowCreate,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    for st in payload.steps:
        if st.tool_slug not in ALL_PROCESSORS:
            raise ValidationError(f"Unknown workflow tool '{st.tool_slug}'.")
    wf = SavedWorkflow(
        user_id=user.id,
        name=payload.name,
        description=payload.description,
        steps_json=[s.model_dump() for s in payload.steps],
    )
    db.add(wf)
    await db.commit()
    await db.refresh(wf)
    return {"id": str(wf.id), "name": wf.name, "description": wf.description, "steps": wf.steps_json}


@router.patch("/{workflow_id}")
async def update_workflow(
    workflow_id: uuid.UUID,
    payload: WorkflowUpdate,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    wf = (
        await db.execute(select(SavedWorkflow).where(SavedWorkflow.id == workflow_id, SavedWorkflow.user_id == user.id))
    ).scalar_one_or_none()
    if not wf:
        raise NotFoundError("Workflow not found.")
    if payload.name is not None:
        wf.name = payload.name
    if payload.description is not None:
        wf.description = payload.description
    if payload.steps is not None:
        for st in payload.steps:
            if st.tool_slug not in ALL_PROCESSORS:
                raise ValidationError(f"Unknown workflow tool '{st.tool_slug}'.")
        wf.steps_json = [s.model_dump() for s in payload.steps]
    await db.commit()
    return {"id": str(wf.id), "name": wf.name, "steps": wf.steps_json}


@router.delete("/{workflow_id}")
async def delete_workflow(
    workflow_id: uuid.UUID,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    wf = (
        await db.execute(select(SavedWorkflow).where(SavedWorkflow.id == workflow_id, SavedWorkflow.user_id == user.id))
    ).scalar_one_or_none()
    if not wf:
        raise NotFoundError("Workflow not found.")
    await db.delete(wf)
    await db.commit()
    return {"status": "deleted"}


@router.post("/execute", response_model=ProcessingJobOut)
async def execute_ad_hoc_workflow(
    payload: WorkflowRunRequest,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobOut:
    if not payload.steps:
        raise ValidationError("Provide at least one workflow step.")
    return await _run_workflow_steps(
        db,
        actor=actor,
        file_ids=payload.file_ids,
        steps=[s.model_dump() for s in payload.steps],
    )


@router.post("/{workflow_id}/run", response_model=ProcessingJobOut)
async def run_saved_workflow(
    workflow_id: uuid.UUID,
    payload: WorkflowRunRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobOut:
    wf = (
        await db.execute(select(SavedWorkflow).where(SavedWorkflow.id == workflow_id, SavedWorkflow.user_id == user.id))
    ).scalar_one_or_none()
    if not wf:
        raise NotFoundError("Workflow not found.")
    wf.run_count += 1
    wf.last_run_at = utcnow()
    await db.commit()
    return await _run_workflow_steps(
        db,
        actor=Actor(user=user, guest_session_id=None),
        file_ids=payload.file_ids,
        steps=list(wf.steps_json),
    )


async def _run_workflow_steps(
    db: AsyncSession,
    *,
    actor: Actor,
    file_ids: list[uuid.UUID],
    steps: list[dict[str, Any]],
) -> ProcessingJobOut:
    coordinator = JobCoordinator()
    for st in steps:
        await coordinator.ensure_tool_allowed(db, str(st["tool_slug"]), is_guest=not actor.is_authenticated)

    storage = StorageService()
    input_files: list[UploadedFile] = []
    for fid in file_ids:
        input_files.append(
            await storage.get_owned_file(
                db, fid, user_id=actor.user_id, guest_session_id=actor.guest_session_id
            )
        )

    job = await coordinator.create_job(
        db,
        tool_slug="custom-workflow",
        category="workflow",
        input_files=input_files,
        parameters={"steps": steps},
        user_id=actor.user_id,
        guest_session_id=actor.guest_session_id,
    )
    await coordinator.run_sync_or_async(
        db,
        job=job,
        processor=_build_chained_processor(steps),
        input_files=input_files,
        background=False,
    )
    return await serialize_job(db, job)
