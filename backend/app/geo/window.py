"""What the GEO window shows, from the checks and from the audits, and what it sends to an agent."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.geo import answers, audits, by_name, olostep
from app.geo.questions import NAME, saved, shown_names
from app.geo.reports import SEVERITIES, State, find_states, latest_check, newest_check
from app.models import GeoFinding, GeoFix, GeoReport, Site


def _fixable(finding: GeoFinding) -> bool:
    """An agent can do it. What it cannot know, the owner has said by now."""
    by = finding.data["fixable_by"]
    return by == "agent" or (by == "needs_facts" and bool(finding.answers))


def _shown(finding: GeoFinding, state: State, places: list[dict[str, Any]], held: bool) -> dict[str, Any]:
    return {
        **finding.data,
        "id": finding.id,
        "check": finding.check,
        "severity": finding.severity,
        "places": places,
        "state": state.name,
        "request_id": state.request_id,
        "answers": [a["answer"] for a in finding.answers or []],
        "can_fix": state.free and _fixable(finding) and not held,
    }


async def _asked(session: AsyncSession, site: Site, research: dict[str, Any] | None) -> dict[str, Any]:
    """What is asked through Olostep: whether that can be done, what it takes at most, and what has come of it."""
    key, questions, last = await olostep.key(session, site), saved(site), await answers.latest(session, site)
    count = len(questions["questions"]) if questions else 0
    return {
        "olostep": {
            "ready": key.ready, "problem": key.problem, "secret": olostep.SECRET,
            "audit_credits": olostep.audit_price(count or olostep.MAX_QUESTIONS), "answers_credits": olostep.answers_price(count),
        },
        "questions": [{**{k: q[k] for k in ("id", "text", "query")}, "by_name": q["intent"] == NAME} for q in questions["questions"]] if questions else [],
        "names": shown_names(site),
        "answers": last and answers.shown(last, site, research),
    }  # fmt: skip


def _summary(review: GeoReport, audit: dict[str, Any]) -> str:
    """The agent that reads the code knows about the name only what the research has said."""
    rivals = [c["name"] for c in audit["research"]["competitors"]] if audit["research"] else []
    named = by_name.in_google(audit["google"], review.data)
    return by_name.honest(review.data["report"]["summary"], named, review.data.get("write_in", "en"), rivals)


async def look(session: AsyncSession, site: Site) -> dict[str, Any]:
    """All that the GEO window shows."""
    newest = await newest_check(session, site.id)
    scan, checked = await latest_check(session, site)
    review, reviewed = await audits.latest_review(session, site)
    commits = await audits.commits_of(session, reviewed)
    audit = await audits.look(session, site)
    states = await find_states(session, site.id, [*checked, *reviewed])
    running = bool(newest and newest.GeoReport.status == "running" and not newest.lost)
    held = bool(audit["run"] and audit["run"]["status"] == audits.RUNNING)
    error = None
    if newest and newest.GeoReport.data.get("url") == site.production_url:
        error = "The check was cut off. Try again" if newest.lost else newest.GeoReport.error

    def order(finding: GeoFinding) -> tuple[int, int]:
        return SEVERITIES.index(finding.severity), finding.position

    return {
        "address": site.production_url,
        "running": running,
        "opening": newest.GeoReport.data.get("opened", []) if running else [],
        "left": newest.GeoReport.data.get("left", 0) if running else 0,
        "error": error,
        "scan": scan and {
            "checked_at": scan.created_at,
            "address": scan.data["address"],
            "pages": scan.data["pages"],
            "opened": scan.data.get("opened", []),
            "checks": scan.data["checks"],
            "bots": scan.data["bots"],
            "findings": [_shown(f, states[f.id], f.data["places"], held) for f in checked],
        },
        **audit,
        **await _asked(session, site, audit["research"]),
        "review": review and {
            **review.data["report"],
            "summary": _summary(review, audit),
            "commit": review.commit_sha,
            "left_out": review.data["left_out"],
            "findings": [
                _shown(
                    f, states[f.id],
                    [{**p, "url": audits.file_link(site, commits[f.report_id], p)} for p in f.data["places"]], held,
                )
                for f in sorted(reviewed, key=order)
            ],
        },
    }  # fmt: skip


# --- Sending findings to an agent ---------------------------------------------------------


async def refuse_foreign(session: AsyncSession, site: Site, ids: list[uuid.UUID]) -> None:
    """404 unless every finding is this site's. The site itself is known to be the user's."""
    ours = select(func.count()).select_from(GeoFinding).join(GeoReport)
    known = await session.scalar(ours.where(GeoReport.site_id == site.id, GeoFinding.id.in_(ids)))
    if known != len(set(ids)):
        raise HTTPException(status_code=404, detail="Finding not found")


async def claim(session: AsyncSession, site: Site, request_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    """Note that the request is to fix these. Call it with the site locked, before the commit."""
    if await audits.is_running(session, site.id):
        message = "Wait until the audit is done: it is reading the site as it is now"
        raise HTTPException(status_code=409, detail={"code": "findings_held", "message": message})
    _, checked = await latest_check(session, site)
    _, reviewed = await audits.latest_review(session, site)
    chosen = [f for f in [*checked, *reviewed] if f.id in set(ids)]
    if len(chosen) != len(set(ids)) or not all(_fixable(f) for f in chosen):
        message = "The site was checked again since then. Choose from the new list"
        raise HTTPException(status_code=409, detail={"code": "findings_changed", "message": message})
    states = await find_states(session, site.id, chosen)
    if taken := [f for f in chosen if not states[f.id].free]:
        message = f"“{taken[0].data['title']}” is being fixed already"
        raise HTTPException(status_code=409, detail={"code": "findings_taken", "message": message})
    session.add_all(GeoFix(request_id=request_id, finding_id=f.id) for f in chosen)
