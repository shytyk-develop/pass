import asyncio
import logging
import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_session
from app.github import GitHubClient, GitHubError
from app.models import Request, RequestStatus
from app.schemas import FileChangeOut, RequestCreate, RequestOut
from app.worker import run_request_job

logger = logging.getLogger("pass.api")
router = APIRouter(prefix="/requests", tags=["requests"])


@router.post("", response_model=RequestOut, status_code=201)
async def create_request(
    body: RequestCreate,
    session: AsyncSession = Depends(get_session),
) -> Request:
    req = Request(text=body.text.strip(), status=RequestStatus.thinking)
    session.add(req)
    await session.commit()
    await session.refresh(req)

    # Load empty events for response shape
    result = await session.execute(
        select(Request).where(Request.id == req.id).options(selectinload(Request.events))
    )
    req = result.scalar_one()

    task = asyncio.create_task(run_request_job(req.id))
    task.add_done_callback(
        lambda t: logger.error("Background job error: %s", t.exception())
        if not t.cancelled() and t.exception()
        else None
    )
    return req


@router.get("/{request_id}", response_model=RequestOut)
async def get_request(
    request_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> Request:
    result = await session.execute(
        select(Request).where(Request.id == request_id).options(selectinload(Request.events))
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Request not found")
    row.events.sort(key=lambda e: e.ts)
    return row


@router.get("/{request_id}/changes", response_model=list[FileChangeOut])
async def get_request_changes(
    request_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    """Files changed on the request's branch compared with main."""
    row = await session.get(Request, request_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Request not found")
    if row.branch is None:
        return []  # branch not created yet
    try:
        comparison = await GitHubClient().compare("main", row.branch)
    except (GitHubError, httpx.HTTPError) as exc:
        logger.warning("Compare for request %s failed: %r", request_id, exc)
        raise HTTPException(status_code=502, detail="Could not load changes from GitHub") from exc
    return comparison.get("files") or []
