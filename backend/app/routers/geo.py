import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app import jobs
from app.agent_setup import require_agent
from app.auth import check_origin, current_user
from app.db import get_session
from app.geo import answers, audits, export, olostep, questions, reports, window
from app.geo.audit import Customers
from app.models import GeoReport, User
from app.providers import CLAUDE
from app.schemas import GeoAnswers, GeoAnswersStart, GeoAuditStart, GeoHidden, GeoKeyIn, GeoNamesIn, GeoOut, GeoQuestionsIn, GeoTextOut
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
        jobs.start_geo(audit_id)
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
    more = {"write_in": body.report_language, "olostep": body.olostep}
    if report_id := await audits.start(session, site, customers, body.provider, body.model, body.effort, **more):
        jobs.start_geo(report_id)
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
    jobs.start_geo(report_id)
    return await window.look(session, site)


# --- Google and AI assistants -------------------------------------------------------------


@router.put("/olostep", response_model=GeoOut)
async def say_key(
    site_id: uuid.UUID,
    body: GeoKeyIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """The owner says that the key of Olostep is in the repository’s secrets. Pass never sees it, and takes their word."""
    site = await own_site(session, site_id, user)
    await olostep.say_key(session, site, body.ready)
    return await window.look(session, site)


@router.put("/questions", response_model=GeoOut)
async def change_questions(
    site_id: uuid.UUID,
    body: GeoQuestionsIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """The whole list as it is to be, at most ten. 409 `audit_running`: that audit may be writing them."""
    site = await own_site(session, site_id, user)
    await lock_site(session, site.id)
    await session.refresh(site)
    if await audits.is_running(session, site.id):
        detail = {"code": "audit_running", "message": "Wait until the audit is done: it is asking these questions"}
        raise HTTPException(status_code=409, detail=detail)
    questions.change(site, [q.model_dump() for q in body.questions])
    await session.commit()
    return await window.look(session, site)


@router.put("/names", response_model=GeoOut)
async def confirm_names(
    site_id: uuid.UUID,
    body: GeoNamesIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """The owner says what they are called, the whole list. The latest AI answers are counted anew by it, and nobody is asked again."""
    site = await own_site(session, site_id, user)
    await lock_site(session, site.id)
    await session.refresh(site)
    questions.confirm(site, body.names)
    await session.commit()
    return await window.look(session, site)


@router.get("/answers", response_model=list[GeoTextOut])
async def read_answers(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[dict[str, Any]]:
    """What the AI assistants have said, word for word. GET /geo leaves it out, because it is asked every few seconds."""
    site = await own_site(session, site_id, user)
    last = await answers.latest(session, site)
    return answers.shown(last, site, await audits.latest_research(session, site))["answers"] if last else []


@router.post("/answers", response_model=GeoOut, status_code=202)
async def check_answers(
    site_id: uuid.UUID,
    body: GeoAnswersStart,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Ask the AI assistants the same questions again. Returns at once; one that is going on already is not repeated.

    409 `no_olostep`, `no_questions`: something has to be there first. 409 `price_changed`: it would take more by now.
    """
    site = await own_site(session, site_id, user)
    await olostep.require_key(session, site)
    await lock_site(session, site.id)
    await refuse_while_restoring(session, site.id)
    if report_id := await answers.start(session, site, body.credits):
        jobs.start_geo(report_id)
    return await window.look(session, site)


@router.post("/answers/stop", response_model=GeoOut, status_code=202)
async def stop_answers(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Take back what has not begun. What is under way may still come to its end and be paid for."""
    site = await own_site(session, site_id, user)
    if await answers.stop(session, site) is None:
        detail = {"code": "not_running", "message": "This is over already"}
        raise HTTPException(status_code=409, detail=detail)
    return await window.look(session, site)


@router.post("/answers/retry", response_model=GeoOut, status_code=202)
async def retry_answers(
    site_id: uuid.UUID,
    body: GeoAnswersStart,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Read what is ordered already, and order only what never was. `credits`: the limit that the person has seen."""
    site = await own_site(session, site_id, user)
    await olostep.require_key(session, site)
    await lock_site(session, site.id)
    await refuse_while_restoring(session, site.id)
    last = await answers.latest(session, site)
    if last is not None and last.status == answers.RUNNING:
        return await window.look(session, site)  # somebody was quicker, in another tab
    report_id = await answers.retry(session, site, body.credits)
    if report_id is None:
        detail = {"code": "nothing_to_retry", "message": "There is nothing to try again here. Check the AI answers anew"}
        raise HTTPException(status_code=409, detail=detail)
    jobs.start_geo(report_id)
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


@router.put("/findings/{finding_id}/hidden", response_model=GeoOut)
async def hide_finding(
    site_id: uuid.UUID,
    finding_id: uuid.UUID,
    body: GeoHidden,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """The owner says that it is not relevant: no agent gets it, and later checks and audits leave it hidden. Or wants it back.
    409 if it is in a request, or not in the list any more."""
    site = await own_site(session, site_id, user)
    await window.set_hidden(session, site, finding_id, body.hidden)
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
    if not any(shown[part] for part in ("scan", "research", "review", "google", "answers")):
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
