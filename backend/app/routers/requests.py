import asyncio
import logging
import uuid
from collections.abc import Coroutine
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import check_origin, current_user
from app.db import get_session
from app.github import client_for
from app.models import Event, Request, RequestStatus, Site, User
from app.schemas import FileChangeOut, RequestCreate, RequestOut, RequestSummaryOut
from app.sites import own_site
from app.worker import run_request_job, run_ship_job

logger = logging.getLogger("pass.api")
router = APIRouter(
    prefix="/requests",
    tags=["requests"],
    dependencies=[Depends(current_user), Depends(check_origin)],
)

# A job writes an event at least every few minutes. After this long without one it is gone:
# the server was restarted in the middle of it.
LOST_AFTER = timedelta(minutes=20)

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


async def _load_request(session: AsyncSession, request_id: uuid.UUID, user: User) -> Request:
    """The user's own request with its events; 404 for anyone else's."""
    result = await session.execute(
        select(Request)
        .join(Site)
        .where(Request.id == request_id, Site.user_id == user.id)
        .options(selectinload(Request.events))
        .execution_options(populate_existing=True)
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Request not found")
    row.events.sort(key=lambda e: e.ts)
    return row


async def _release_lost(session: AsyncSession, site: Site) -> None:
    """End requests whose job is gone, so that they do not look busy for ever.

    A lost deployment goes back to review: approving again picks up where it stopped.
    """
    last_event = (
        select(func.max(Event.ts)).where(Event.request_id == Request.id).scalar_subquery()
    )
    silent = func.coalesce(last_event, Request.created_at) < datetime.now(timezone.utc) - LOST_AFTER
    working = (RequestStatus.thinking, RequestStatus.working, RequestStatus.building)
    for statuses, new_status, text in (
        (working, RequestStatus.failed, "Pass was restarted while working on this. Send it again"),
        (
            (RequestStatus.deploying,),
            RequestStatus.review,
            "Pass was restarted while shipping this. Approve it again",
        ),
    ):
        lost = await session.scalars(
            update(Request)
            .where(Request.site_id == site.id, Request.status.in_(statuses), silent)
            .values(status=new_status)
            .returning(Request.id)
            .execution_options(synchronize_session=False)
        )
        for request_id in lost.all():
            session.add(Event(request_id=request_id, source="pass", level="error", text=text))
    await session.commit()


@router.get("", response_model=list[RequestSummaryOut])
async def list_requests(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    """The site's history, newest first."""
    site = await own_site(session, site_id, user)
    await _release_lost(session, site)
    rows = await session.execute(
        select(
            Request.id,
            Request.text,
            Request.status,
            Request.created_at,
            func.coalesce(func.max(Event.ts), Request.created_at).label("updated_at"),
        )
        .outerjoin(Event)
        .where(Request.site_id == site.id)
        .group_by(Request.id)
        .order_by(Request.created_at.desc(), Request.id)
    )
    return [dict(row) for row in rows.mappings()]


@router.post("", response_model=RequestOut, status_code=201)
async def create_request(
    body: RequestCreate,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Request:
    site = await own_site(session, body.site_id, user)
    req = Request(site_id=site.id, text=body.text.strip(), status=RequestStatus.thinking)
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
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Request:
    return await _load_request(session, request_id, user)


@router.post("/{request_id}/approve", response_model=RequestOut, status_code=202)
async def approve_request(
    request_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Request:
    """Ship the draft: pull request, squash merge into the default branch, production deployment.

    Returns at once with status `deploying`; poll GET /requests/{id} for `live`. Safe to repeat:
    a request that is already deploying or live is returned unchanged.
    """
    merged = (await _load_request(session, request_id, user)).status == RequestStatus.failed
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
    if claimed.rowcount:
        session.add(Event(request_id=request_id, source="pass", level="info", text="Approved"))
    await session.commit()
    row = await _load_request(session, request_id, user)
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
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    """Files changed on the request's branch compared with the default branch."""
    row = await _load_request(session, request_id, user)
    if row.branch is None:
        return []  # branch not created yet
    site = await own_site(session, row.site_id, user)
    comparison = await client_for(site).compare(site.default_branch, row.branch)
    return comparison.get("files") or []
