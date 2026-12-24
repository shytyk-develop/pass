import asyncio
import logging
import uuid
from collections.abc import Coroutine
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import check_origin, current_user
from app.db import get_session
from app.github import GitHubClient, GitHubError
from app.models import Request, RequestStatus
from app.schemas import FileChangeOut, RequestCreate, RequestOut
from app.worker import run_request_job, run_ship_job

logger = logging.getLogger("pass.api")
router = APIRouter(
    prefix="/requests",
    tags=["requests"],
    dependencies=[Depends(current_user), Depends(check_origin)],
)

# asyncio keeps only weak references to tasks; hold them until they finish.
_jobs: set[asyncio.Task] = set()


def _start_job(job: Coroutine[Any, Any, None]) -> None:
    def done(task: asyncio.Task) -> None:
        _jobs.discard(task)
        if not task.cancelled() and task.exception():
            logger.error("Background job error: %s", task.exception())

    task = asyncio.create_task(job)
    _jobs.add(task)
    task.add_done_callback(done)


async def _load_request(session: AsyncSession, request_id: uuid.UUID) -> Request:
    result = await session.execute(
        select(Request)
        .where(Request.id == request_id)
        .options(selectinload(Request.events))
        .execution_options(populate_existing=True)
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Request not found")
    row.events.sort(key=lambda e: e.ts)
    return row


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

    _start_job(run_request_job(req.id))
    return req


@router.get("/{request_id}", response_model=RequestOut)
async def get_request(
    request_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> Request:
    return await _load_request(session, request_id)


@router.post("/{request_id}/approve", response_model=RequestOut, status_code=202)
async def approve_request(
    request_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> Request:
    """Ship the draft: pull request, squash merge into main, production deployment.

    Returns at once with status `deploying`; poll GET /requests/{id} for `live`. Safe to repeat:
    a request that is already deploying or live is returned unchanged.
    """
    merged = (await _load_request(session, request_id)).status == RequestStatus.failed
    # One conditional UPDATE, so that two clicks cannot start two jobs.
    claimed = await session.execute(
        update(Request)
        .where(
            Request.id == request_id,
            Request.preview_url.is_not(None),
            or_(
                Request.status == RequestStatus.review,
                # Merged, but production did not come up: approving again re-checks it.
                and_(Request.status == RequestStatus.failed, Request.pr_number.is_not(None)),
            ),
        )
        .values(status=RequestStatus.deploying)
    )
    await session.commit()
    row = await _load_request(session, request_id)
    if claimed.rowcount:
        _start_job(run_ship_job(request_id, merged))
    elif row.status == RequestStatus.review:
        raise HTTPException(status_code=409, detail="This draft has no changes to ship")
    elif row.status not in (RequestStatus.deploying, RequestStatus.live):
        raise HTTPException(
            status_code=409, detail=f"Only a draft in review can be approved, not {row.status.value}"
        )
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
