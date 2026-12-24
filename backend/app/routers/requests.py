import logging
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import jobs
from app.agent_setup import can_run
from app.auth import AuthError, check_origin, current_user
from app.db import get_session
from app.github import GitHubError, client_for
from app.models import STOPPABLE, AgentRun, Event, Request, RequestStatus, Site, User
from app.schemas import FileChangeOut, RequestCreate, RequestOut, RequestSummaryOut, Revision
from app.sites import own_site

logger = logging.getLogger("pass.requests")

router = APIRouter(
    prefix="/requests",
    tags=["requests"],
    dependencies=[Depends(current_user), Depends(check_origin)],
)


async def _load_request(session: AsyncSession, request_id: uuid.UUID, user: User) -> Request:
    """The user's own request with its events; 404 for anyone else's."""
    result = await session.execute(
        select(Request)
        .join(Site)
        .where(Request.id == request_id, Site.user_id == user.id)
        .options(selectinload(Request.events), selectinload(Request.runs))
        .execution_options(populate_existing=True)
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Request not found")
    row.events.sort(key=lambda e: e.ts)
    return row


def _event(request_id: uuid.UUID, text: str) -> Event:
    return Event(request_id=request_id, source="pass", level="info", text=text)


async def _require_agent(site: Site) -> None:
    """Only Claude works on requests, so there is nothing to start without it."""
    if not await can_run(client_for(site), site):
        raise HTTPException(
            status_code=409,
            detail={"code": "agent_not_ready", "message": "Connect Claude to this site first"},
        )


@router.get("", response_model=list[RequestSummaryOut])
async def list_requests(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    """The site's history, newest first."""
    site = await own_site(session, site_id, user)
    stop_requested_at = (
        select(AgentRun.stop_requested_at)
        .where(AgentRun.request_id == Request.id)
        .order_by(AgentRun.created_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(
            Request.id,
            Request.text,
            Request.status,
            and_(Request.status.in_(STOPPABLE), stop_requested_at.is_not(None)).label("stopping"),
            Request.created_at,
            func.coalesce(func.max(Event.ts), Request.created_at).label("updated_at"),
        )
        .outerjoin(Event)
        .where(Request.site_id == site.id)
        .group_by(Request.id)
        .order_by(Request.created_at.desc(), Request.id)
    )
    history = [dict(row) for row in rows.mappings()]

    # A job can also die without a restart, for example when the database is away for a while.
    # New requests have no deadline yet; give their job the time to start.
    deadline = func.coalesce(Request.watched_until, Request.created_at + jobs.LEASE)
    abandoned = select(Request.id).where(
        Request.site_id == site.id, Request.status.in_(jobs.UNFINISHED), deadline < func.now()
    )
    for request_id in await session.scalars(abandoned):
        jobs.start(request_id)
    return history


@router.post("", response_model=RequestOut, status_code=201)
async def create_request(
    body: RequestCreate,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Request:
    """Ask Claude for a change. 409 if Claude is not set up for the site."""
    site = await own_site(session, body.site_id, user)
    await _require_agent(site)
    text = body.text.strip()
    req = Request(id=uuid.uuid4(), site_id=site.id, text=text, status=RequestStatus.queued)
    session.add(req)
    await session.flush()
    session.add(AgentRun(request_id=req.id, text=text, model=body.model, effort=body.effort))
    session.add(_event(req.id, f"New request · “{text}”"))
    await session.commit()
    jobs.start(req.id)
    return await _load_request(session, req.id, user)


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
    await _load_request(session, request_id, user)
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
        jobs.start(request_id)
    elif row.status == RequestStatus.review:
        raise HTTPException(status_code=409, detail="This draft has no changes to ship")
    elif row.status not in (RequestStatus.deploying, RequestStatus.live):
        raise HTTPException(
            status_code=409,
            detail=f"Only a draft in review can be approved, not {row.status.value}",
        )
    return row


@router.post("/{request_id}/revise", response_model=RequestOut, status_code=202)
async def revise_request(
    request_id: uuid.UUID,
    body: Revision,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Request:
    """Ask Claude to change the draft, in the same branch. If that fails, the draft stays."""
    row = await _load_request(session, request_id, user)
    if row.status == RequestStatus.review:
        await _require_agent(await own_site(session, row.site_id, user))
    # One conditional UPDATE, so that two clicks cannot start two runs.
    claimed = await session.execute(
        update(Request)
        .where(
            Request.id == request_id,
            Request.status == RequestStatus.review,
            Request.branch.is_not(None),
        )
        .values(status=RequestStatus.queued)
        .execution_options(synchronize_session=False)
    )
    if not claimed.rowcount:
        raise HTTPException(status_code=409, detail="Only a draft in review can be changed")
    text = body.text.strip()
    session.add(AgentRun(request_id=request_id, text=text, model=body.model, effort=body.effort))
    session.add(_event(request_id, f"Revision · “{text}”"))
    await session.commit()
    jobs.start(request_id)
    return await _load_request(session, request_id, user)


@router.post("/{request_id}/stop", response_model=RequestOut, status_code=202)
async def stop_request(
    request_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Request:
    """Cancel Claude's run. Safe to repeat.

    The answer has `stopping` until GitHub confirms that the run is over; poll GET /requests/{id}.
    """
    row = await _load_request(session, request_id, user)
    if row.status not in STOPPABLE or not row.runs or row.stopping:
        return row
    run = row.runs[-1]
    run.stop_requested_at = datetime.now(timezone.utc)
    session.add(_event(request_id, "Stop requested"))
    await session.commit()
    if run.workflow_run_id:
        # The job that follows the run cancels it too, in case this fails. This is only sooner.
        site = await own_site(session, row.site_id, user)
        try:
            await client_for(site).cancel_run(run.workflow_run_id)
        except (GitHubError, AuthError, httpx.HTTPError) as exc:
            logger.warning("Run %s not cancelled at once: %r", run.workflow_run_id, exc)
    return await _load_request(session, request_id, user)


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
