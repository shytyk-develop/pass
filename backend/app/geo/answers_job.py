"""The work of asking AI assistants: short runs on GitHub, one after the other, and nobody's machine that waits.

The first run hands the questions over and waits up to three minutes. What is not ready then is looked at again later, by
runs that only read. Stop is a run too: it takes back what has not begun. Between them Pass sleeps, or is not there at
all: it goes by what the database says, and app/jobs.py picks it up again.

An answer costs money, so handing the questions over happens once. If nobody can tell whether it has happened, the person
decides, and never Pass.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent_setup import SetupBlocked, forget_key, update_file
from app.auth import AuthError
from app.claude_run import REASON, NotSeenYet, RunFailed, find_run, start_workflow, when_there
from app.db import SessionLocal
from app.geo.answers import DONE, FAILED, LOOK_AT, STOPPED, asked_last, next_look, open_engines
from app.geo.audit_result import ARCHIVE_BYTES, Unusable, lines, unpack
from app.geo.olostep import KEY, KEY_PROBLEM, WHY, read_answers
from app.github import GitHubClient, GitHubError, client_for
from app.models import GeoReport, Site
from app.worker import (
    DISPATCH_TRIES,
    FIND_RUN_TRIES,
    GITHUB_SILENCE,
    NEW_RUN,
    RETRYABLE,
    SEE_FILE_TRIES,
    Stopped,
    artifact_of,
    cancel_run,
    error_text,
    is_final,
    jobs_of,
    run_of,
)

logger = logging.getLogger("pass.answers")

POLL_INTERVAL = 5.0  # seconds, while a run is at work
LOOK_FOR_STOP = 5.0  # and between two runs
FILE_TRIES = 6
# A run that is cancelled still saves the numbers of its batches. Only one that hangs is ended by force.
FORCE_CANCEL_AFTER = timedelta(minutes=5)
SEND, COLLECT, CANCEL = "send", "collect", "cancel"
LOST_SIGHT = "unknown"  # not a word of GitHub: its run is over, and it does not say what became of this job
NEVER_BEGAN = ("startup_failure", "cancelled")
ASKS = "Ask the assistants"  # the step of the workflow that has the key
LATE = "Olostep wasn’t ready after 40 minutes. The answers are ordered, so trying again later only reads them"
LOST = "GitHub didn’t say whether it has started, so Pass doesn’t start it a second time by itself. Look in the Actions tab there, then try again"
# After these the later looks would find the same.
NO_USE = ("no_olostep_key", "olostep_key")


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _pause(seconds: float) -> None:
    await asyncio.sleep(seconds)


async def _save(session: AsyncSession, report: GeoReport, **changes: Any) -> None:
    report.data = {**report.data, **changes}  # SQLAlchemy sees only a new object
    await session.commit()


async def _stopping(session: AsyncSession, report: GeoReport) -> bool:
    await session.refresh(report, ["stop_requested_at"])
    await session.commit()  # do not keep a database connection while waiting
    return report.stop_requested_at is not None


# --- What comes next ----------------------------------------------------------------------


async def _plan(session: AsyncSession, report: GeoReport, action: str, engines: Sequence[str], **changes: Any) -> None:
    number = report.data["round"] + 1
    now = {"action": action, "engines": list(engines), "branch": f"pass/answers-{report.id.hex[:12]}-{number}", "taken": [], "again": False}
    report.run_id = report.dispatched_at = None
    await _save(session, report, round=number, now=now, **changes)


def _looks(report: GeoReport) -> int:
    """How many of the times have passed. Pass may have slept through several: one look makes up for all of them."""
    asked = asked_last(report)
    return sum(asked + after <= _now() for after in LOOK_AT)


async def _next(session: AsyncSession, report: GeoReport) -> bool:
    """Decide on the next run, and wait until it is due. False: there is none."""
    while True:
        waiting, data = open_engines(report), report.data
        if await _stopping(session, report):
            if waiting:
                await _plan(session, report, CANCEL, waiting)
                return True
            raise Stopped
        if data["send"]:
            await _plan(session, report, SEND, data["send"], looks=0)
            return True
        if not waiting:
            return False
        due = next_look(report)
        if data["look_now"]:
            await _plan(session, report, COLLECT, waiting, look_now=False, looks=_looks(report))
            return True
        if due is None:
            raise RunFailed(LATE)
        if _now() >= due:
            await _plan(session, report, COLLECT, waiting, looks=_looks(report))
            return True
        await _pause(min(LOOK_FOR_STOP, max(0.0, (due - _now()).total_seconds())))


# --- One run on GitHub --------------------------------------------------------------------


def _inputs(report: GeoReport) -> dict[str, str]:
    data, now = report.data, report.data["now"]
    batches = {name: {key: data["results"][name][key] for key in ("batch", "asked_at")} for name in open_engines(report) if name in now["engines"]}
    settings = {"country": data["country"], "language": data["language"], "engines": now["engines"], "action": now["action"]}
    return {
        "mode": "answers",
        "task": "none",
        "address": data["url"],
        "questions": json.dumps({"version": 1, "names": data["names"], "questions": data["questions"]}, ensure_ascii=False),
        "olostep": json.dumps(settings | ({"known": {"batches": batches}} if batches else {})),
        "branch": now["branch"],
        # GitHub wants these for every run. There is no agent in this one.
        "provider": "claude",
        "auth": "subscription",
        "model": "none",
        "effort": "",
    }


async def _find(session: AsyncSession, gh: GitHubClient, report: GeoReport) -> dict[str, Any] | None:
    for _ in range(FIND_RUN_TRIES):
        await _pause(POLL_INTERVAL)
        if found := await find_run(gh, report.data["now"]["branch"], set()):
            return {"workflow_run_id": found["id"], "html_url": found["html_url"]}
    return None


async def _dispatch(gh: GitHubClient, report: GeoReport, base: str) -> dict[str, Any] | None:
    for attempt in range(1, SEE_FILE_TRIES + 1):
        try:
            return await start_workflow(gh, base, _inputs(report))
        except NotSeenYet:
            if attempt == SEE_FILE_TRIES:
                raise
        await _pause(POLL_INTERVAL)


async def _update(session: AsyncSession, report: GeoReport, site: Site) -> None:
    for attempt in range(1, DISPATCH_TRIES + 1):
        try:
            await update_file(session, site)
            return
        except SetupBlocked as exc:
            raise RunFailed(str(exc)) from exc
        except RETRYABLE as exc:
            await session.rollback()
            for row in (report, site):
                await session.refresh(row)
            if is_final(exc) or attempt == DISPATCH_TRIES:
                raise
            logger.warning("Answers %s: can't look at the workflow file: %r", report.id, exc)
        await _pause(POLL_INTERVAL)


def _is_refusal(exc: Exception) -> bool:
    return isinstance(exc, (RunFailed, AuthError, httpx.ConnectError, httpx.ConnectTimeout)) or (isinstance(exc, GitHubError) and exc.status is not None and exc.status < 500)


async def _launch(session: AsyncSession, gh: GitHubClient, report: GeoReport, site: Site) -> bool:
    """Start the run, exactly once. False: it was stopped before that.

    GitHub's answer can get lost, and then the run is looked for by its name. If it is not found, one that only reads is
    started again. One that orders is not: it could have begun all the same, and would be paid for twice.
    """
    action = report.data["now"]["action"]
    if report.dispatched_at is None and action != CANCEL:  # there is something to cancel only if our file is there
        await _update(session, report, site)
    for attempt in range(1, DISPATCH_TRIES + 1):
        details = None
        if report.dispatched_at is not None:
            details = await _find(session, gh, report)
            if details is None and action == SEND and not report.data["now"]["again"]:
                raise RunFailed(LOST)
        if details is None:
            if action != CANCEL and await _stopping(session, report):
                return False
            report.dispatched_at = _now()
            await _save(session, report, now={**report.data["now"], "again": False})
            try:
                details = await _dispatch(gh, report, site.default_branch)
            except (*RETRYABLE, RunFailed) as exc:
                if _is_refusal(exc):  # nothing has started, that much is certain
                    report.dispatched_at = None
                    await session.commit()
                if isinstance(exc, RunFailed) or is_final(exc) or attempt == DISPATCH_TRIES:
                    raise
                logger.warning("Answers %s: dispatch failed: %r", report.id, exc)
                await _pause(POLL_INTERVAL)
        if details:
            report.run_id, report.run_url = details["workflow_run_id"], details["html_url"]
            try:
                await session.commit()
            except Exception:
                # The site was removed in this very moment, so nobody else knows about the run.
                await gh.cancel_run(details["workflow_run_id"])
                raise
            return True
    raise RunFailed(LOST)


def _title(engine: str) -> str:
    return f"AI answers ({engine})"


async def _reason(gh: GitHubClient, job: dict[str, Any]) -> str | None:
    """The script's own word for why there is nothing, from the log of the job."""
    try:
        said = [word for word, _ in REASON.findall(await when_there(lambda: gh.job_log(job["id"]), lambda: _pause(POLL_INTERVAL)))]
    except (GitHubError, AuthError, httpx.HTTPError) as exc:
        logger.warning("Can't read why job %s failed: %r", job["id"], exc)
        return None
    return next((word for word in reversed(said) if word in WHY), None)


def _has_asked(job: dict[str, Any]) -> bool:
    """The step with the key has begun, so something may be ordered and paid for."""
    if any(s.get("name") == ASKS and s.get("status") != "queued" and s.get("conclusion") != "skipped" for s in job.get("steps") or []):
        return True
    return job["conclusion"] == LOST_SIGHT


async def _without_file(gh: GitHubClient, report: GeoReport, engine: str, job: dict[str, Any]) -> dict[str, Any]:
    """The job has left nothing. What was known stays, and a batch that could exist is not forgotten."""
    action, known = report.data["now"]["action"], report.data["results"].get(engine)
    word = await _reason(gh, job) if job["conclusion"] == "failure" else None
    if action == COLLECT and known:
        return {**known, "why": word or "olostep_unknown"}
    if action == CANCEL and known:
        return {**known, "state": "stopped", "why": word or "olostep_unknown"}
    nothing = {"batch": None, "credits": None, "seconds": None, "answers": [], "asked_at": None}
    if _has_asked(job):
        return {**nothing, "state": "unsure", "why": word if word == "secret_found" else "olostep_unsure", "asked_at": job.get("started_at")}
    if report.stop_requested_at:
        return {**nothing, "state": "stopped", "why": None}
    return {**nothing, "state": "failed", "why": word or "olostep_unknown"}


async def _take(session: AsyncSession, gh: GitHubClient, report: GeoReport, engine: str, job: dict[str, Any], tries: dict[str, int]) -> bool:
    """What the job of one assistant has brought, for the window at once. False: its file has yet to show up."""
    data = report.data
    found, archive = await artifact_of(gh, report.run_id, f"pass-answers-{engine}", ARCHIVE_BYTES)
    if not found and (_has_asked(job) or job["conclusion"] == "success"):
        tries[engine] = tries.get(engine, 0) + 1
        if tries[engine] < FILE_TRIES:
            return False
    result = None
    if found:
        try:
            if archive is None:
                raise Unusable("It is too large")
            inside = await asyncio.to_thread(unpack, archive, "answers.json", lines)
            result = read_answers(inside, engine, data["questions"], data["url"], data["country"], data["language"])
        except Unusable as exc:
            logger.warning("Answers %s: the file of %s can't be used: %r", report.id, engine, exc.__cause__ or exc)
            known = data["results"].get(engine)
            nothing = {"batch": None, "credits": None, "seconds": None, "answers": [], "asked_at": job.get("started_at")}
            result = {**(known or {**nothing, "state": "unsure"}), "why": "olostep_form"}
    await _put(session, report, engine, result or await _without_file(gh, report, engine, job))
    return True


async def _put(session: AsyncSession, report: GeoReport, engine: str, result: dict[str, Any]) -> None:
    data = report.data
    result["asked_at"] = result["asked_at"] or (data["results"].get(engine) or {}).get("asked_at")
    now = {**data["now"], "taken": [*data["now"]["taken"], engine]}
    await _save(session, report, results={**data["results"], engine: result}, now=now, send=[e for e in data["send"] if e != engine])


async def _follow(session: AsyncSession, gh: GitHubClient, report: GeoReport) -> None:
    """Until the run is over. Each assistant is taken as soon as its job is done."""
    cancelled, silent_since = False, None
    tries: dict[str, int] = {}
    while True:
        stop = await _stopping(session, report) and report.stop_requested_at
        now = report.data["now"]
        new = report.dispatched_at is not None and _now() - report.dispatched_at < NEW_RUN
        try:
            if stop and now["action"] != CANCEL and (not cancelled or _now() - stop > FORCE_CANCEL_AFTER):
                await cancel_run(gh, report.run_id, cancelled, new)
                cancelled = True
            try:
                run = await run_of(gh, report.run_id, new)
            except GitHubError as exc:
                if exc.status != 404 or not now["again"]:
                    raise
                # Somebody has deleted the run, and trying again finds no more than before. The other batches can still be read.
                gone = {"conclusion": LOST_SIGHT}
                for engine in [e for e in now["engines"] if e not in now["taken"]]:
                    await _put(session, report, engine, await _without_file(gh, report, engine, gone))
                return
            jobs = {job["name"]: job for job in await jobs_of(gh, report.run_id)}
            complete = True
            for engine in now["engines"]:
                if engine in report.data["now"]["taken"]:
                    continue
                job = jobs.get(_title(engine))
                if job and job["status"] == "completed":
                    complete = await _take(session, gh, report, engine, job, tries) and complete
                elif run["status"] == "completed":
                    # The list of the jobs is a little behind. If it stays so, something may have been ordered all the same.
                    # Only a run that GitHub could not even begin has no jobs at all.
                    late = f"job of {engine}"
                    tries[late] = tries.get(late, 0) + 1
                    began = job["status"] != "queued" if job else bool(jobs) or run.get("conclusion") not in NEVER_BEGAN
                    ended = {**(job or {}), "conclusion": LOST_SIGHT if began else "cancelled"}
                    complete = tries[late] >= FILE_TRIES and await _take(session, gh, report, engine, ended, tries) and complete
            silent_since = None
        except RETRYABLE as exc:
            await session.rollback()
            await session.refresh(report)
            silent_since = silent_since or _now()
            if is_final(exc) or _now() - silent_since > GITHUB_SILENCE:
                raise
            logger.warning("Answers %s: poll failed: %r", report.id, exc)
        else:
            if run["status"] == "completed" and complete:
                return
        await _pause(POLL_INTERVAL)


async def _clean_up(gh: GitHubClient, run_id: int) -> None:
    """Anyone can download the files of a run in a public repository. Pass has them, and the numbers of the batches too."""
    try:
        for artifact in await gh.list_artifacts(run_id):
            if artifact["name"].startswith("pass-answers-"):
                await gh.delete_artifact(artifact["id"])
    except (GitHubError, AuthError, httpx.HTTPError) as exc:
        logger.warning("Run %s: its files stay on GitHub for a day: %r", run_id, exc)


async def _settle(session: AsyncSession, gh: GitHubClient, report: GeoReport, site: Site) -> None:
    """The run is over. What it says about the key is about the key, whatever else there is."""
    data, now = report.data, report.data["now"]
    began, run_id = report.dispatched_at, report.run_id
    results = [data["results"][name] for name in now["engines"] if name in data["results"]]
    report.run_id = report.dispatched_at = None
    known = data["results"]
    if now["action"] == CANCEL:  # once is enough: whoever did not confirm it is not asked for ever
        known = {name: {**one, "state": "stopped", "why": one["why"] or "olostep_unknown"} if name in open_engines(report) else one for name, one in known.items()}
    await _save(session, report, now=None, send=[], results=known)
    if run_id and all(one["why"] != "olostep_form" for one in results):
        await _clean_up(gh, run_id)
    if now["action"] == SEND and not results and not report.stop_requested_at:
        raise RunFailed("GitHub ended the run before anybody was asked. The run on GitHub has the details")
    words = [one["why"] for one in results]
    if problem := next((KEY_PROBLEM[word] for word in words if word in KEY_PROBLEM), None):
        await forget_key(session, site, KEY, problem, began or _now())
    if now["action"] == COLLECT and open_engines(report) and (word := next((w for w in words if w in NO_USE), None)):
        raise RunFailed(f"{WHY[word]}. The answers are ordered already, so trying again only reads them")


# --- All of it ----------------------------------------------------------------------------


async def _work(session: AsyncSession, gh: GitHubClient, report: GeoReport, site: Site) -> None:
    while True:
        if report.data["now"] is None and not await _next(session, report):
            return
        if report.run_id is None and not await _launch(session, gh, report, site):
            await _save(session, report, now=None)
            continue
        await _follow(session, gh, report)
        await _settle(session, gh, report, site)


async def run_answers_job(report_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        row = (await session.execute(select(GeoReport, Site).join(Site).where(GeoReport.id == report_id))).one_or_none()
        if row is None:
            logger.info("Answers %s are gone: their site was removed", report_id)
            return
        report, site = row.GeoReport, row.Site
        failure: Exception | None = None
        try:
            await _work(session, client_for(site), report, site)
        except Exception as exc:
            await session.rollback()
            if await session.scalar(select(GeoReport.id).where(GeoReport.id == report_id)) is None:
                logger.info("Answers %s are gone: their site was removed", report_id)
                return
            if not isinstance(exc, (Stopped, RunFailed)):
                logger.exception("Answers %s failed", report_id)
            failure = exc
        try:
            await session.refresh(report)
            report.status = DONE if failure is None else STOPPED if isinstance(failure, Stopped) else FAILED
            report.error = error_text(failure) if report.status == FAILED else None
            if report.error and (now := report.data["now"]) and now["action"] == CANCEL:
                report.error = f"The stop didn’t reach Olostep, so the answers may still be made and paid for. {report.error}"
            report.finished_at = _now()
            await session.commit()
        except Exception:
            logger.exception("Failed to record the end of answers %s", report_id)
