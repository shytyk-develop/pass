"""Checks of a site in the database: starting one, keeping what it finds, and what became of it.

A finding is one row for as long as the checks keep finding it, so its id stays the same in the window
and in the requests that fix it. Whether it is in a draft is worked out from those requests each time.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any, NamedTuple

from fastapi import HTTPException
from sqlalchemy import Row, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.geo.pages import line
from app.geo.scan import Scan, scan
from app.models import (
    STOPPABLE,
    Event,
    GeoFinding,
    GeoFix,
    GeoReport,
    Request,
    RequestStatus,
    Site,
)
from app.versions import lock_site

logger = logging.getLogger("pass.geo")

SCAN = "scan"
ONCE_IN = timedelta(minutes=1)
# No check takes this long: the server that made it is gone.
LOST = timedelta(minutes=5)
# The hosting may show the old page for a moment after a change went live.
AGAIN_AFTER = 30.0  # seconds
SEVERITIES = ("blocker", "important", "nice")

OPEN, FIXED = "open", "fixed"


# --- Starting a check ---------------------------------------------------------------------


async def _newest(session: AsyncSession, site_id: uuid.UUID) -> Row[Any] | None:
    """The latest check, whatever became of it, with its age and whether nobody works on it any more."""
    age = func.clock_timestamp() - GeoReport.created_at
    lost = (GeoReport.status == "running") & (age > LOST)
    rows = await session.execute(
        select(GeoReport, age.label("age"), lost.label("lost"))
        .where(GeoReport.site_id == site_id, GeoReport.kind == SCAN)
        .order_by(GeoReport.created_at.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )
    return rows.first()


def _new(site: Site) -> GeoReport:
    # Not now(), which is when the transaction began: a change may have gone live since then.
    return GeoReport(
        id=uuid.uuid4(), site_id=site.id, kind=SCAN, status="running",
        data={"url": site.production_url}, created_at=func.clock_timestamp(),
    )  # fmt: skip


async def start(session: AsyncSession, site: Site) -> uuid.UUID | None:
    """A check that the person asked for. None: one is going on already."""
    await lock_site(session, site.id)
    await session.refresh(site, ["production_url"])
    if not site.production_url:
        message = "Add the site’s address first"
        raise HTTPException(status_code=409, detail={"code": "no_address", "message": message})
    newest = await _newest(session, site.id)
    if newest and newest.GeoReport.status == "running" and not newest.lost:
        await session.commit()
        return None
    if newest and newest.age < ONCE_IN:
        left = max(1, round((ONCE_IN - newest.age).total_seconds()))
        message = f"The site was checked a moment ago. Try again in {left} s"
        raise HTTPException(status_code=429, detail={"code": "too_soon", "message": message})
    report = _new(site)
    session.add(report)
    await session.commit()
    return report.id


async def _outdated(session: AsyncSession, site_id: uuid.UUID) -> bool:
    """The site was checked before, and something went live since the latest check began."""
    checked = select(GeoReport.id).where(
        GeoReport.site_id == site_id, GeoReport.kind == SCAN, GeoReport.status == "done"
    )
    if await session.scalar(checked.limit(1)) is None:
        return False
    # The last thing said about a request that is live is that it is.
    went_live = await session.scalar(
        select(func.max(Event.ts))
        .join(Request)
        .where(Request.site_id == site_id, Request.status == RequestStatus.live)
    )
    newest = await _newest(session, site_id)
    return went_live is not None and (newest.lost or newest.GeoReport.created_at < went_live)


async def start_again(session: AsyncSession, site_id: uuid.UUID) -> uuid.UUID | None:
    """A check after something went live, unless there was one since then. Safe to call at any time."""
    if not await _outdated(session, site_id):
        return None
    await lock_site(session, site_id)
    site = await session.get(Site, site_id, populate_existing=True)
    if site is None or not site.production_url or not await _outdated(session, site_id):
        await session.commit()
        return None
    report = _new(site)
    session.add(report)
    await session.commit()
    return report.id


# --- Making it ----------------------------------------------------------------------------


async def run(report_id: uuid.UUID, again: bool = False) -> None:
    """Read the site and keep what was found. `again`: something has just gone live."""
    try:
        async with SessionLocal() as session:
            report = await session.get(GeoReport, report_id)
            if report is None:
                return
            site_id, url = report.site_id, report.data["url"]
            owner = await session.scalar(select(Site.user_id).where(Site.id == site_id))
            better, worse = await _expected(session, site_id) if again else (set(), set())
        found = await scan(url, owner)
        if any(r.check in (worse if r.status == "passed" else better) for r in found.results):
            await asyncio.sleep(AGAIN_AFTER)
            found = await scan(url, owner)
        async with SessionLocal() as session:
            await _keep(session, report_id, site_id, found)
    except asyncio.CancelledError:
        # The server shuts down. Without this row the next one knows that the check has yet to be made.
        await _forget(report_id)
        raise
    except Exception:
        logger.exception("Check %s failed", report_id)
        async with SessionLocal() as session:
            await session.execute(
                update(GeoReport)
                .where(GeoReport.id == report_id)
                .values(status="failed", error="Something went wrong in Pass. Try again", finished_at=func.now())
            )
            await session.commit()


async def _forget(report_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        unfinished = delete(GeoReport).where(GeoReport.id == report_id, GeoReport.status == "running")
        await session.execute(unfinished)
        await session.commit()


async def _known(session: AsyncSession, site_id: uuid.UUID) -> dict[str, GeoFinding]:
    rows = await session.scalars(
        select(GeoFinding)
        .join(GeoReport)
        .where(GeoReport.site_id == site_id, GeoReport.kind == SCAN)
        .order_by(GeoFinding.seen_at)
    )
    return {finding.key: finding for finding in rows}


async def _expected(session: AsyncSession, site_id: uuid.UUID) -> tuple[set[str], set[str]]:
    """Which checks may well turn out otherwise than before, now that something went live: those that it was
    to put right, and, after going back to a version, those that were put right since then. If they don't,
    the hosting may still have shown the old page."""
    known = (await _known(session, site_id)).values()
    states = await find_states(session, site_id, [f for f in known if f.status == OPEN])
    better = {f.check for f in known if f.id in states and states[f.id].name == "published"}
    last = await session.execute(
        select(Request.restore_sha)
        .join(Event)
        .where(Request.site_id == site_id, Request.status == RequestStatus.live)
        .order_by(Event.ts.desc())
        .limit(1)
    )
    worse = {f.check for f in known if f.status == FIXED} if last.scalar() else set()
    return better, worse


async def _keep(session: AsyncSession, report_id: uuid.UUID, site_id: uuid.UUID, found: Scan) -> None:
    await lock_site(session, site_id)
    report = await session.get(GeoReport, report_id, populate_existing=True)
    if report is None:
        await session.commit()
        return  # the site was removed meanwhile
    report.status, report.finished_at = "done", func.clock_timestamp()
    report.data = {
        "url": report.data["url"],
        "address": found.address,
        "pages": found.pages,
        "checks": [{"check": r.check, "status": r.status, "note": line(r.note)} for r in found.results],
        "bots": found.bots,
    }
    later = select(GeoReport.id).where(
        GeoReport.site_id == site_id,
        GeoReport.kind == SCAN,
        GeoReport.status == "done",
        GeoReport.created_at > report.created_at,
    )
    if await session.scalar(later.limit(1)) is None:
        await _take_over(session, report, found)
    await session.commit()


async def _take_over(session: AsyncSession, report: GeoReport, found: Scan) -> None:
    """Bring the findings up to date with the latest check."""
    known = await _known(session, report.site_id)
    before = {
        r.id: r.data.get("url")
        for r in await session.scalars(
            select(GeoReport).where(GeoReport.id.in_({f.report_id for f in known.values()}))
        )
    }
    for position, result in enumerate(found.results):
        found_key = result.finding and result.finding.key
        if found_key and found_key not in known:
            new = GeoFinding(id=uuid.uuid4(), key=found_key, check=result.check)
            session.add(new)
            known[found_key] = new
        for old in [f for f in known.values() if f.check == result.check]:
            if old.key == found_key:
                old.status = OPEN  # also when it is back
                old.severity, old.data = result.finding.severity, result.finding.data
                old.seen_at = report.created_at
            elif old.status != OPEN:
                continue
            elif result.status == "passed" or (result.finding and found.pages):
                old.status = FIXED  # there is nothing, or something else in its place
            elif before[old.report_id] != report.data["url"]:
                continue  # it was seen at another address, and nobody knows about this one
            # What could not be checked stays as it was seen last. So do the links of a site that is shut now.
            old.report_id, old.position = report.id, position


# --- What became of the findings ----------------------------------------------------------


class State(NamedTuple):
    """`name`: open; working: an agent is on it; shipping; draft: waits for approval; merged: but the site
    was not built with it; published: but not checked since."""

    name: str
    request_id: uuid.UUID | None = None  # the request that it is in

    @property
    def free(self) -> bool:
        """It can be sent to an agent. Also from a draft: there is no other way to give one up."""
        return self.name in ("open", "draft")


async def find_states(
    session: AsyncSession, site_id: uuid.UUID, findings: Iterable[GeoFinding]
) -> dict[uuid.UUID, State]:
    findings = list(findings)
    last_words = (
        select(func.max(Event.ts)).where(Event.request_id == Request.id).correlate(Request).scalar_subquery()
    )
    # A later change that went live has brought the ones merged before it along.
    last_live = (
        select(func.max(Request.merged_at))
        .where(Request.site_id == site_id, Request.status == RequestStatus.live)
        .scalar_subquery()
    )
    not_built = (
        (Request.status == RequestStatus.failed)
        & Request.merged_at.is_not(None)
        & or_(last_live.is_(None), Request.merged_at > last_live)
    )
    rows = await session.execute(
        select(GeoFix.finding_id, Request.id, Request.status, last_words.label("said"), not_built.label("not_built"))
        .join(Request, Request.id == GeoFix.request_id)
        .where(GeoFix.finding_id.in_([f.id for f in findings]))
        .order_by(Request.created_at.desc())
    )
    fixes: dict[uuid.UUID, list[Row[Any]]] = {}
    for row in rows:
        fixes.setdefault(row.finding_id, []).append(row)
    return {f.id: _state(f, fixes.get(f.id, [])) for f in findings}


def _state(finding: GeoFinding, fixes: list[Row[Any]]) -> State:
    """The newest request of the kind that says most. One that ended without a draft says nothing."""
    ways = (
        ("working", lambda r: r.status in STOPPABLE),
        ("shipping", lambda r: r.status == RequestStatus.deploying),
        ("merged", lambda r: r.not_built),
        ("published", lambda r: r.status == RequestStatus.live and r.said and r.said > finding.seen_at),
        ("draft", lambda r: r.status == RequestStatus.review),
    )
    for name, holds in ways:
        if row := next(filter(holds, fixes), None):
            return State(name, row.id)
    return State("open")


async def _latest(session: AsyncSession, site: Site) -> tuple[GeoReport | None, list[GeoFinding]]:
    """The latest finished check of the site's address, and what is still to fix."""
    report = await session.scalar(
        select(GeoReport)
        .where(GeoReport.site_id == site.id, GeoReport.kind == SCAN, GeoReport.status == "done")
        .order_by(GeoReport.created_at.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )
    if report is None or report.data["url"] != site.production_url:
        return None, []  # another address is another site
    findings = await session.scalars(
        select(GeoFinding)
        .where(GeoFinding.report_id == report.id, GeoFinding.status == OPEN)
        .execution_options(populate_existing=True)
    )
    return report, sorted(findings, key=lambda f: (SEVERITIES.index(f.severity), f.position))


async def look(session: AsyncSession, site: Site) -> dict[str, Any]:
    """All that the GEO window shows."""
    newest = await _newest(session, site.id)
    report, findings = await _latest(session, site)
    states = await find_states(session, site.id, findings)
    error = None
    if newest and newest.GeoReport.data.get("url") == site.production_url:
        error = "The check was cut off. Try again" if newest.lost else newest.GeoReport.error
    return {
        "address": site.production_url,
        "running": bool(newest and newest.GeoReport.status == "running" and not newest.lost),
        "error": error,
        "scan": report and {
            "checked_at": report.created_at,
            "address": report.data["address"],
            "pages": report.data["pages"],
            "checks": report.data["checks"],
            "bots": report.data["bots"],
            "findings": [
                {
                    **f.data, "id": f.id, "check": f.check, "severity": f.severity, "state": states[f.id].name,
                    "request_id": states[f.id].request_id,
                    "can_fix": states[f.id].free and f.data["fixable_by"] == "agent",
                }
                for f in findings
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
    _, findings = await _latest(session, site)
    chosen = [f for f in findings if f.id in set(ids)]
    if len(chosen) != len(set(ids)) or any(f.data["fixable_by"] != "agent" for f in chosen):
        message = "The site was checked again since then. Choose from the new list"
        raise HTTPException(status_code=409, detail={"code": "findings_changed", "message": message})
    states = await find_states(session, site.id, chosen)
    if taken := [f for f in chosen if not states[f.id].free]:
        message = f"“{taken[0].data['title']}” is being fixed already"
        raise HTTPException(status_code=409, detail={"code": "findings_taken", "message": message})
    session.add_all(GeoFix(request_id=request_id, finding_id=f.id) for f in chosen)
