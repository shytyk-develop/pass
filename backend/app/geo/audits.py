"""Full audits of a site in the database: starting, stopping and repeating one, and what it has given.

An audit is a row of `geo_reports` with a list of steps in its data. Each step ends by itself: what one has given stays
when another fails or is stopped. The window shows the latest research there is and the latest report on the code, and
they may be of two audits: a failed review does not take the findings away that were there before.
The work itself is in app/geo/audit_job.py.
"""
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable, Collection, Sequence
from datetime import datetime, timedelta, timezone
from itertools import count
from typing import Any
from urllib.parse import quote, urlsplit

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.geo.addresses import read as read_address
from app.geo.audit import Customers
from app.geo.source import FOREIGN
from app.geo.reports import ONCE_IN, OPEN, SCAN
from app.models import GeoFinding, GeoFix, GeoReport, Site
from app.versions import lock_site, merged_requests, still_in

AUDIT = "audit"
CHECKS, RESEARCH, REVIEW = STEPS = ("checks", "research", "review")
JOBS = (RESEARCH, REVIEW)  # on GitHub
WAITING, RUNNING, DONE, FAILED, SKIPPED, STOPPED = "waiting", "running", "done", "failed", "skipped", "stopped"

# GitHub keeps what the research has found for a day, and a repeated review needs it.
AGAIN_WITHIN = timedelta(hours=23)
# A later report has not found it any more, or has said it in another way.
GONE = "gone"

# Top-level domains of two letters that say nothing about a country.
NOT_A_COUNTRY = frozenset({"ac", "ai", "cc", "co", "eu", "fm", "gg", "io", "la", "ly", "me", "nu", "sh", "so", "to", "tv", "ws"})


def _steps() -> list[dict[str, Any]]:
    return [
        {"id": name, "state": WAITING, "started_at": None, "finished_at": None, "error": None, "conclusion": None}
        for name in STEPS
    ]


def step(report: GeoReport, name: str) -> dict[str, Any]:
    return next(s for s in report.data["steps"] if s["id"] == name)


def customers_of(report: GeoReport) -> Customers:
    data = report.data
    return Customers(data["country"], data["language"], data["market"] or "")


async def newest(session: AsyncSession, site_id: uuid.UUID, *having: Any) -> GeoReport | None:
    return await session.scalar(
        select(GeoReport)
        .where(GeoReport.site_id == site_id, GeoReport.kind == AUDIT, *having)
        .order_by(GeoReport.created_at.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )


async def is_running(session: AsyncSession, site_id: uuid.UUID) -> bool:
    return await newest(session, site_id, GeoReport.status == RUNNING) is not None


# --- Starting, stopping, trying again -----------------------------------------------------


def _not_so_fast(began: datetime | None) -> None:
    """An audit starts with reading the site, and the address may be anybody's. So this has a limit, like the checks."""
    left = ONCE_IN - (datetime.now(timezone.utc) - began) if began else timedelta()
    if left > timedelta():
        message = f"The last audit began a moment ago. Try again in {max(1, round(left.total_seconds()))} s"
        raise HTTPException(status_code=429, detail={"code": "too_soon", "message": message})


async def start(
    session: AsyncSession, site: Site, customers: Customers, provider: str, model: str, effort: str, write_in: str = "en"
) -> uuid.UUID | None:
    """A new audit. None: one is going on already."""
    await lock_site(session, site.id)
    await session.refresh(site, ["production_url"])
    if not site.production_url:
        message = "Add the site’s address first"
        raise HTTPException(status_code=409, detail={"code": "no_address", "message": message})
    if await is_running(session, site.id):
        await session.commit()
        return None
    last = await newest(session, site.id)
    _not_so_fast(last and last.created_at)
    site.country, site.language, site.market = customers.country, customers.language, customers.market or None
    report = GeoReport(
        id=uuid.uuid4(), site_id=site.id, kind=AUDIT, status=RUNNING, provider=provider, model=model, effort=effort or None,
        data={"url": site.production_url, **customers._asdict(), "write_in": write_in, "round": 1, "attempt": 1, "steps": _steps()},
        created_at=func.clock_timestamp(),
    )  # fmt: skip
    session.add(report)
    await session.commit()
    return report.id


async def stop(session: AsyncSession, site: Site) -> GeoReport | None:
    """Ask for the end of the audit. What is ready stays. None: there is nothing to stop."""
    await lock_site(session, site.id)
    report = await newest(session, site.id, GeoReport.status == RUNNING)
    if report is not None and report.stop_requested_at is None:
        report.stop_requested_at = datetime.now(timezone.utc)
    await session.commit()
    return report


def can_retry(report: GeoReport, site: Site) -> bool:
    return (
        report.status in (FAILED, STOPPED)
        and report.data["url"] == site.production_url
        and datetime.now(timezone.utc) - report.created_at < AGAIN_WITHIN
    )


def _fresh(steps: list[dict[str, Any]], again: Collection[str]) -> list[dict[str, Any]]:
    """`again`: these have yet to begin."""
    return [new if new["id"] in again else old for new, old in zip(_steps(), steps, strict=True)]


def begin_again(report: GeoReport, names: Collection[str]) -> None:
    """These steps in a new run. A research that had nothing to go by still has nothing, unless the site is read again."""
    again = {name for name in names if CHECKS in names or step(report, name)["state"] != SKIPPED}
    counters = {"attempt": 1, "round": report.data["round"] + 1, "redo": None}
    report.data = {**report.data, **counters, "steps": _fresh(report.data["steps"], again)}
    report.run_id = report.run_url = report.dispatched_at = None


async def retry(session: AsyncSession, site: Site) -> uuid.UUID | None:
    """The steps that did not get to their end, and those that need them. None: there is nothing to repeat."""
    await lock_site(session, site.id)
    await session.refresh(site, ["production_url"])
    report = await newest(session, site.id)
    if report is None or not can_retry(report, site):
        await session.commit()
        return None
    data = report.data
    checked = step(report, CHECKS)
    if checked["state"] != DONE:
        _not_so_fast(datetime.fromisoformat(checked["started_at"]) if checked["started_at"] else None)
        begin_again(report, STEPS)
    elif report.run_id is None:
        begin_again(report, JOBS)
    else:
        # A research that was skipped because the pages have no text would be skipped again.
        lost = [s for s in data["steps"] if s["state"] not in (DONE, SKIPPED)]
        again = {s["id"] for s in lost} | (
            {REVIEW} if any(s["id"] == RESEARCH for s in lost) and step(report, REVIEW)["state"] != SKIPPED else set()
        )
        # GitHub repeats what has failed there. A job whose answer only Pass could not use has to be named.
        redo = lost[0]["id"] if lost and lost[0]["conclusion"] == "success" else None
        report.data = {**data, "attempt": data["attempt"] + 1, "redo": redo, "steps": _fresh(data["steps"], again)}
        report.dispatched_at = datetime.now(timezone.utc)
    report.status, report.error, report.finished_at, report.stop_requested_at = RUNNING, None, None, None
    await session.commit()
    return report.id


# --- Keeping the findings -----------------------------------------------------------------


def _about(finding: dict[str, Any]) -> str:
    """By this a later audit knows a finding again: by its check and by the first file that it names."""
    return hashlib.sha256(f"{finding['check']}\n{finding['places'][0]['file']}".encode()).hexdigest()[:32]


def _quotes(places: list[dict[str, Any]]) -> set[str]:
    return {place["quote"] for place in places if place["quote"]}


# There may be several about one file. The words tell them apart, and without the same words their order does.
_SAME: tuple[Callable[[dict[str, Any], dict[str, Any]], bool], ...] = (
    lambda old, new: bool(_quotes(old["places"]) & _quotes(new["places"])),
    lambda old, new: old["title"] == new["title"],
    lambda old, new: True,
)


def recognised(findings: Sequence[dict[str, Any]], known: dict[str, dict[str, Any]]) -> list[str]:
    """The key of each finding: a known one, or a new one. `known`: key → what it was."""
    free: dict[str, list[str]] = {}
    for key in sorted(known):
        free.setdefault(key.rpartition("-")[0], []).append(key)
    keys: dict[int, str] = {}
    for same in _SAME:
        for number, finding in enumerate(findings):
            left = free.get(_about(finding), [])
            if number not in keys and (key := next((k for k in left if same(known[k], finding)), None)):
                left.remove(key)
                keys[number] = key
    for number, finding in enumerate(findings):
        if number not in keys:
            taken = {*known, *keys.values()}
            keys[number] = next(key for n in count() if (key := f"{_about(finding)}-{n}") not in taken)
    return [keys[number] for number in range(len(findings))]


async def keep_findings(
    session: AsyncSession, report: GeoReport, findings: Sequence[dict[str, Any]], read_at: datetime
) -> None:
    """Call it with the site locked, before the commit. `read_at`: what has gone live since then, the agent did not see."""
    rows = await session.scalars(
        select(GeoFinding).join(GeoReport).where(GeoReport.site_id == report.site_id, GeoReport.kind == AUDIT)
    )
    known = {finding.key: finding for finding in rows}
    for finding in known.values():
        if finding.report_id == report.id:
            finding.status = GONE
    keys = recognised(findings, {key: row.data for key, row in known.items()})
    for position, (key, found) in enumerate(zip(keys, findings, strict=True)):
        row = known.get(key)
        if row is None:
            row = GeoFinding(id=uuid.uuid4(), key=key, check=found["check"])
            session.add(row)
        elif row.data["ask"] != found["ask"]:
            row.answers = None  # they were to other questions
        row.report_id, row.position, row.seen_at, row.status = report.id, position, read_at, OPEN
        row.severity = found["severity"]
        row.data = {key: value for key, value in found.items() if key not in ("check", "severity")}


async def answer(session: AsyncSession, site: Site, finding_id: uuid.UUID, answers: list[str]) -> None:
    """What only the owner knows, for the agent that is going to fix it."""
    await lock_site(session, site.id)  # a new report may bring other questions in this very moment
    finding = await session.scalar(
        select(GeoFinding).join(GeoReport).where(GeoFinding.id == finding_id, GeoReport.site_id == site.id)
    )
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    ask = finding.data.get("ask") or []
    if len(answers) != len(ask) or not any(answers):
        raise HTTPException(status_code=422, detail={"code": "no_answer", "message": "Answer at least one of the questions"})
    finding.answers = [{"question": q, "answer": a} for q, a in zip(ask, answers, strict=True)]
    await session.commit()


# --- What the window shows ----------------------------------------------------------------


async def _undone(session: AsyncSession, site: Site, report: GeoReport) -> list[GeoFinding]:
    """What was fixed when the agent read the code, and is not any more: the site went back to an earlier version."""
    read_at = datetime.fromisoformat(report.data["read_at"])
    merged = await merged_requests(session, site.id)
    then = still_in([r for r in merged if r.merged_at is None or r.merged_at <= read_at])
    if not (gone := then - still_in(merged)):
        return []
    rows = await session.scalars(
        select(GeoFinding)
        .join(GeoReport)
        .where(
            GeoReport.site_id == site.id,
            GeoReport.kind == AUDIT,
            GeoReport.id != report.id,
            GeoReport.data["url"].astext == site.production_url,
            GeoFinding.status == OPEN,
            GeoFinding.id.in_(select(GeoFix.finding_id).where(GeoFix.request_id.in_(gone))),
        )
        .execution_options(populate_existing=True)
    )
    return list(rows)


async def commits_of(session: AsyncSession, findings: Sequence[GeoFinding]) -> dict[uuid.UUID, str | None]:
    """Report → the commit that its agent has read."""
    ids = {finding.report_id for finding in findings}
    return {id: sha for id, sha in await session.execute(select(GeoReport.id, GeoReport.commit_sha).where(GeoReport.id.in_(ids)))}


async def is_foreign(session: AsyncSession, site: Site) -> bool:
    """The last audit that could compare them has found that the repository is not the source of the site."""
    last = await newest(session, site.id, GeoReport.data.has_key("foreign"), GeoReport.data["url"].astext == site.production_url)
    return last is not None and last.data["foreign"]


async def latest_review(session: AsyncSession, site: Site) -> tuple[GeoReport | None, list[GeoFinding]]:
    """The latest report on the code, and what is still to fix of it. None about the code of another site."""
    if await is_foreign(session, site):
        return None, []
    report = await newest(
        session, site.id, GeoReport.data.has_key("report"), GeoReport.data["url"].astext == site.production_url
    )
    if report is None:
        return None, []
    rows = await session.scalars(
        select(GeoFinding)
        .where(GeoFinding.report_id == report.id, GeoFinding.status == OPEN)
        .execution_options(populate_existing=True)
    )
    return report, [*rows, *await _undone(session, site, report)]


def file_link(site: Site, commit: str | None, place: dict[str, Any]) -> str | None:
    """The file on GitHub, exactly as the agent has read it."""
    if not place["exists"]:
        return None
    return f"https://github.com/{site.repo}/blob/{commit}/{quote(place['file'])}"


async def _customers(session: AsyncSession, site: Site) -> dict[str, Any]:
    """Who they are, or a guess from what the site says about itself."""
    last = await newest(session, site.id)
    write_in = {"report_language": last.data.get("write_in", "en") if last else "en"}
    if site.country and site.language:
        return {"country": site.country, "language": site.language, "market": site.market or "", "known": True, **write_in}
    said = await session.scalar(
        select(GeoReport.data["language"].astext)
        .where(GeoReport.site_id == site.id, GeoReport.kind == SCAN, GeoReport.status == DONE)
        .order_by(GeoReport.created_at.desc())
        .limit(1)
    )
    language, _, region = (said or "").replace("_", "-").partition("-")
    domain = (urlsplit(site.production_url or "").hostname or "").rpartition(".")[2]
    country = region if len(region) == 2 else domain if len(domain) == 2 and domain not in NOT_A_COUNTRY else ""
    country = {"UK": "GB"}.get(country.upper(), country.upper())
    language = "nb" if language.lower() == "no" else language
    is_code = len(language) == 2 and language.isascii() and language.isalpha()
    return {
        "country": country if country.isascii() and country.isalpha() else "",
        "language": language.lower() if is_code else "",
        "market": "",
        "known": False,
        **write_in,
    }


def _run(report: GeoReport, site: Site) -> dict[str, Any]:
    return {
        "id": report.id,
        "status": report.status,
        "stopping": report.status == RUNNING and report.stop_requested_at is not None,
        "created_at": report.created_at,
        "error": report.error,
        "steps": report.data["steps"],
        "run_url": report.run_url,
        "provider": report.provider,
        "model": report.model,
        "effort": report.effort,
        "can_retry": can_retry(report, site),
    }


def _answers(question: dict[str, Any], source: str) -> list[dict[str, Any]]:
    """What each source has answered to a question. So far there is one: the web search of the agent that did the research."""
    status = "named" if question["site_in_results"] else "not_named"
    return [{"source": source, "status": status, "urls": [answer["url"] for answer in question["who_answers"]]}]


def research_out(report: GeoReport) -> dict[str, Any]:
    """The research as it is shown and downloaded, with what Pass has counted itself."""
    data = report.data
    found = data["research"]
    opened = {read_address(url).site for url in data["pages"]}
    source = report.provider or ""
    return {
        **found,
        "sources": [source],
        "questions": [{**q, "answers": _answers(q, source)} for q in found["questions"]],
        **data["research_made"],
        "country": data["country"],
        "language": data["language"],
        "market_said": data["market"] or "",
        "competitors": [{**c, "opened": read_address(c["url"]).site in opened} for c in found["competitors"]],
        "site_in_results": sum(q["site_in_results"] for q in found["questions"]),
        "searches": len(data["searches"]),
        "queries": data["queries"],
        "pages": len(data["pages"]),
        "note": data["note"],
    }


async def latest_research(session: AsyncSession, site: Site) -> GeoReport | None:
    return await newest(
        session, site.id, GeoReport.data.has_key("research"), GeoReport.data["url"].astext == site.production_url
    )


async def look(session: AsyncSession, site: Site) -> dict[str, Any]:
    """Everything about audits but the findings, which app/geo/window.py puts together with those of the checks."""
    last = await newest(session, site.id)
    shown = last is not None and (last.status == RUNNING or last.data["url"] == site.production_url)
    research = await latest_research(session, site)
    return {
        "customers": await _customers(session, site),
        "warning": FOREIGN if await is_foreign(session, site) else None,
        "run": _run(last, site) if last and shown else None,
        "research": research_out(research) if research else None,
    }
