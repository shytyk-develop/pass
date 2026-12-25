import logging
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app import jobs
from app.agent_setup import can_run
from app.auth import AuthError, check_origin, current_user
from app.build_files import is_build_file
from app.db import get_session
from app.geo.reports import claim, refuse_foreign
from app.github import GitHubError, client_for
from app.models import (
    STOPPABLE,
    UNFINISHED,
    AgentRun,
    Event,
    Request,
    RequestStatus,
    Site,
    User,
)
from app.providers import BY_ID
from app.restore import refuse_while_busy
from app.schemas import (
    Approval,
    DraftOut,
    FileChangeOut,
    RequestCreate,
    RequestOut,
    RequestSummaryOut,
    Revision,
)
from app.sites import load_request, own_site
from app.versions import (
    draft_state,
    lock_site,
    merged_requests,
    not_built,
    number,
    refuse_while_restoring,
    view_url,
)

logger = logging.getLogger("pass.requests")

router = APIRouter(
    prefix="/requests",
    tags=["requests"],
    dependencies=[Depends(current_user), Depends(check_origin)],
)


def _event(request_id: uuid.UUID, text: str) -> Event:
    return Event(request_id=request_id, source="pass", level="info", text=text)


async def _require_agent(session: AsyncSession, site: Site, provider: str) -> None:
    """Without the file or the provider's key there is nothing to start."""
    if not await can_run(session, client_for(site), site, provider):
        name = BY_ID[provider].name
        message = f"Set {name} up for this site first"
        raise HTTPException(
            status_code=409, detail={"code": "agent_not_ready", "message": message}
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
    # The one who made the draft; without a draft, the latest.
    author = (
        select(AgentRun.request_id, AgentRun.provider, AgentRun.model)
        .ext(distinct_on(AgentRun.request_id))
        .join(Request)
        .where(Request.site_id == site.id)
        .order_by(
            AgentRun.request_id, AgentRun.commit_sha.is_(None), AgentRun.created_at.desc()
        )
        .subquery()
    )
    rows = await session.execute(
        select(
            Request.id,
            Request.text,
            Request.status,
            and_(Request.status.in_(STOPPABLE), stop_requested_at.is_not(None)).label("stopping"),
            Request.restore_sha.is_not(None).label("restore"),
            Request.created_at,
            func.coalesce(func.max(Event.ts), Request.created_at).label("updated_at"),
            author.c.provider,
            author.c.model,
        )
        .outerjoin(Event)
        .outerjoin(author, author.c.request_id == Request.id)
        .where(Request.site_id == site.id)
        .group_by(Request.id, author.c.provider, author.c.model)
        .order_by(Request.created_at.desc(), Request.id)
    )
    merged = await merged_requests(session, site.id)
    known = {r.id: r for r in merged}
    numbers = number(merged)
    waiting = {r.id for r in not_built(merged)}
    history = []
    for row in rows.mappings():
        version = known.get(row["id"]) if row["id"] in numbers else None
        history.append(
            {
                **row,
                "version": numbers.get(row["id"]),
                "view_url": view_url(site, version.deploy_url) if version else None,
                "not_built": row["id"] in waiting,
                "merged": row["id"] in known,
            }
        )

    # A job can also die without a restart, for example when the database is away for a while.
    # New requests have no deadline yet; give their job the time to start.
    deadline = func.coalesce(Request.watched_until, Request.created_at + jobs.LEASE)
    abandoned = select(Request.id).where(
        Request.site_id == site.id, Request.status.in_(UNFINISHED), deadline < func.now()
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
    """Ask an agent for a change. 409 if its provider is not set up for the site.

    With `finding_ids`: 404 unless all are of this site, 409 if one is gone or being fixed already.
    """
    site = await own_site(session, body.site_id, user)
    finding_ids = list(dict.fromkeys(body.finding_ids))
    if finding_ids:
        await refuse_foreign(session, site, finding_ids)
    await _require_agent(session, site, body.provider)
    await lock_site(session, site.id)
    await refuse_while_restoring(session, site.id)
    text = body.text.strip()
    req = Request(id=uuid.uuid4(), site_id=site.id, text=text, status=RequestStatus.queued)
    session.add(req)
    await session.flush()
    session.add(
        AgentRun(
            request_id=req.id,
            text=text,
            provider=body.provider,
            model=body.model,
            effort=body.effort,
        )
    )
    session.add(_event(req.id, f"New request · “{text}”"))
    if finding_ids:
        await claim(session, site, req.id, finding_ids)
    await session.commit()
    jobs.start(req.id)
    return await load_request(session, req.id, user)


@router.get("/{request_id}", response_model=RequestOut)
async def get_request(
    request_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Request:
    return await load_request(session, request_id, user)


@router.get("/{request_id}/draft", response_model=DraftOut)
async def get_draft(
    request_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Whether the draft in review still fits the site. 409 if there is no such draft."""
    row = await load_request(session, request_id, user)
    if row.status != RequestStatus.review or row.branch is None:
        raise HTTPException(status_code=409, detail="There is no draft in review")
    site = await own_site(session, row.site_id, user)
    return await draft_state(client_for(site), site, row)


@router.post("/{request_id}/approve", response_model=RequestOut, status_code=202)
async def approve_request(
    request_id: uuid.UUID,
    body: Approval | None = None,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Request:
    """Ship the draft: pull request, squash merge into the default branch, production deployment.

    Returns at once with status `deploying`; poll GET /requests/{id} for `live`. Safe to repeat:
    a request that is already deploying or live is returned unchanged.

    409 `site_changed`: the preview was made from an earlier site. Send `head` back as `seen` once the
    person has agreed to that.
    """
    row = await load_request(session, request_id, user)
    if row.status == RequestStatus.review and row.branch and row.preview_url:
        site = await own_site(session, row.site_id, user)
        state = await draft_state(client_for(site), site, row)
        if state["changed"] and (body is None or body.seen != state["head"]):
            message = "The site has changed since this preview. The result may look different"
            detail = {"code": "site_changed", "message": message, "head": state["head"]}
            raise HTTPException(status_code=409, detail=detail)
    await lock_site(session, row.site_id)
    if row.status in (RequestStatus.review, RequestStatus.failed):
        await refuse_while_restoring(session, row.site_id, but=row.id)
        if row.restore and not row.merged:
            await refuse_while_busy(session, row.site_id, but=row.id)
    if row.status == RequestStatus.review:
        # The site is about to change, so whether the draft still fits it cannot be told yet.
        shipping = select(Request.id).where(
            Request.site_id == row.site_id,
            Request.status == RequestStatus.deploying,
            Request.id != row.id,
        )
        if await session.scalar(shipping.limit(1)):
            message = "Another change is going live. Approve this one when that is done"
            raise HTTPException(status_code=409, detail={"code": "busy", "message": message})
    # One conditional UPDATE, so that two clicks cannot start two jobs.
    claimed = await session.execute(
        update(Request)
        .where(
            Request.id == request_id,
            or_(Request.preview_url.is_not(None), Request.restore_sha.is_not(None)),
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
    row = await load_request(session, request_id, user)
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
    """Ask an agent to change the draft, in the same branch. If that fails, the draft stays."""
    row = await load_request(session, request_id, user)
    if row.status == RequestStatus.review:
        site = await own_site(session, row.site_id, user)
        await _require_agent(session, site, body.provider)
        await lock_site(session, row.site_id)
        await refuse_while_restoring(session, row.site_id)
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
    session.add(
        AgentRun(
            request_id=request_id,
            text=text,
            provider=body.provider,
            model=body.model,
            effort=body.effort,
            updates_draft=body.update,
        )
    )
    session.add(_event(request_id, f"Revision · “{text}”"))
    await session.commit()
    jobs.start(request_id)
    return await load_request(session, request_id, user)


@router.post("/{request_id}/stop", response_model=RequestOut, status_code=202)
async def stop_request(
    request_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Request:
    """Cancel the agent's run. Safe to repeat.

    The answer has `stopping` until GitHub confirms that the run is over; poll GET /requests/{id}.
    """
    row = await load_request(session, request_id, user)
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
    return await load_request(session, request_id, user)


@router.get("/{request_id}/changes", response_model=list[FileChangeOut])
async def get_request_changes(
    request_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    """Files changed on the request's branch compared with the default branch."""
    row = await load_request(session, request_id, user)
    if row.branch is None:
        return []  # branch not created yet
    site = await own_site(session, row.site_id, user)
    comparison = await client_for(site).compare(site.default_branch, row.branch)
    files = comparison.get("files") or []
    return [
        f | {"build": is_build_file(f["filename"]) or is_build_file(f.get("previous_filename"))}
        for f in files
    ]
