import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app import jobs
from app.agent_setup import require_agent
from app.auth import check_origin, current_user
from app.db import get_session
from app.geo import audits, export, reports, window
from app.geo.audit import Customers
from app.models import GeoReport, User
from app.providers import CLAUDE
from app.schemas import GeoAnswers, GeoAuditStart, GeoOut
from app.sites import own_site
from app.versions import lock_site, refuse_while_restoring

router = APIRouter(
    prefix="/sites/{site_id}/geo",
    tags=["geo"],
    dependencies=[Depends(current_user), Depends(check_origin)],
)


@router.get("", response_model=GeoOut)
async def get_geo(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """The last check of the live site, the last audit, and what became of their findings.

    Poll it while one of them is `running`.
    """
    site = await own_site(session, site_id, user)
    # Usually app/jobs.py has done this already. It has not if the server was restarted just then.
    if report_id := await reports.start_again(session, site.id):
        jobs.check_site(report_id, again=True)
    for audit_id in await session.scalars(jobs.abandoned(GeoReport, site.id)):
        jobs.start_audit(audit_id)
    return await window.look(session, site)


@router.post("/check", response_model=GeoOut, status_code=202)
async def check_geo(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Check the live site. Returns at once with `running`; one that is going on already is not repeated.

    409 `no_address`: Pass does not know where the site is. 429 `too_soon`: once a minute is enough.
    """
    site = await own_site(session, site_id, user)
    if report_id := await reports.start(session, site):
        jobs.check_site(report_id)
    return await window.look(session, site)


@router.post("/audit", response_model=GeoOut, status_code=202)
async def start_audit(
    site_id: uuid.UUID,
    body: GeoAuditStart,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """A full audit with the site owner's Claude. Returns at once; one that is going on already is not repeated.

    409 `no_address`, `agent_not_ready`: something has to be set up first. 409 `restoring`: the site is changing.
    """
    site = await own_site(session, site_id, user)
    await require_agent(session, site, body.provider)
    await lock_site(session, site.id)
    await refuse_while_restoring(session, site.id)
    customers = Customers(body.country, body.language, body.market)
    if report_id := await audits.start(session, site, customers, body.provider, body.model, body.effort, body.report_language):
        jobs.start_audit(report_id)
    return await window.look(session, site)


@router.post("/audit/stop", response_model=GeoOut, status_code=202)
async def stop_audit(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Stop the audit. What is ready stays. Until GitHub has confirmed it, the audit is `stopping`."""
    site = await own_site(session, site_id, user)
    if await audits.stop(session, site) is None:
        detail = {"code": "not_running", "message": "This audit is over already"}
        raise HTTPException(status_code=409, detail=detail)
    return await window.look(session, site)


@router.post("/audit/retry", response_model=GeoOut, status_code=202)
async def retry_audit(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """The steps that have failed or were stopped, and those that need them. 409 after a day."""
    site = await own_site(session, site_id, user)
    await require_agent(session, site, CLAUDE.id)
    await lock_site(session, site.id)
    await refuse_while_restoring(session, site.id)
    if await audits.is_running(session, site.id):
        return await window.look(session, site)  # somebody was quicker, in another tab
    report_id = await audits.retry(session, site)
    if report_id is None:
        detail = {"code": "too_late", "message": "This can’t be repeated any more. Run a new audit"}
        raise HTTPException(status_code=409, detail=detail)
    jobs.start_audit(report_id)
    return await window.look(session, site)


@router.put("/findings/{finding_id}/answers", response_model=GeoOut)
async def answer_finding(
    site_id: uuid.UUID,
    finding_id: uuid.UUID,
    body: GeoAnswers,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """What only the owner knows: one text for each question of the finding, and at least one that is not empty."""
    site = await own_site(session, site_id, user)
    await audits.answer(session, site, finding_id, body.answers)
    return await window.look(session, site)


@router.get("/report.{kind}")
async def download_report(
    site_id: uuid.UUID,
    kind: Literal["json", "md"],
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """All that the window shows, as a file."""
    site = await own_site(session, site_id, user)
    shown = await window.look(session, site)
    if not (shown["scan"] or shown["research"] or shown["review"]):
        raise HTTPException(status_code=404, detail="There is no report yet")
    text, media = (
        (export.as_json(shown), "application/json") if kind == "json" else (export.as_markdown(shown), "text/markdown")
    )
    headers = {
        "Content-Disposition": f'attachment; filename="geo-report.{kind}"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    }
    return Response(text, media_type=f"{media}; charset=utf-8", headers=headers)
