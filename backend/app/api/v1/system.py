"""System health, runtime capabilities, tool catalog, and file recommendations endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.models.files import ToolConfig
from app.services.tool_catalog import (
    EXTENSION_RECOMMENDATIONS,
    TOOL_BY_SLUG,
    get_catalog_dicts,
)

router = APIRouter(prefix="/system", tags=["System"])


@router.get("/health")
async def health(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    await db.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/capabilities")
async def capabilities(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    return settings.runtime_capabilities()


@router.get("/tools")
async def list_tools(db: AsyncSession = Depends(get_db)) -> dict[str, object]:
    rows = (await db.execute(select(ToolConfig))).scalars().all()
    cfg_map = {r.tool_slug: r for r in rows}
    return {"tools": get_catalog_dicts(cfg_map)}


@router.get("/recommend")
async def recommend_tools(filename: str = Query(..., min_length=1)) -> dict[str, object]:
    ext = Path(filename).suffix.lower()
    slugs = EXTENSION_RECOMMENDATIONS.get(ext, ["file-inspector", "zip-create"])
    recommended = [
        {
            "slug": TOOL_BY_SLUG[s].slug,
            "name": TOOL_BY_SLUG[s].name,
            "category": TOOL_BY_SLUG[s].category,
            "description": TOOL_BY_SLUG[s].description,
        }
        for s in slugs
        if s in TOOL_BY_SLUG
    ]
    return {"extension": ext, "recommended": recommended}
