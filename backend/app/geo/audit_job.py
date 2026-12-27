"""The work of an audit: the checks of the live site, then one run on GitHub with two agents, one after the other.

It can be cut off at any point and run again: it goes by what the database and GitHub say (app/jobs.py picks it up).
A step that is done is never lost. What it has given is saved at once, and whatever fails after it, it stays.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Coroutine
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent_setup import SetupBlocked, forget_key, key_of, update_file
from app.auth import AuthError
from app.claude_run import (
    MEANING,
    NO_TOKEN,
    REASON,
    TIME_LIMIT,
    TIME_LIMIT_SLACK,
    NotSeenYet,
    Reason,
    RunFailed,
    duration,
    explain,
    find_run,
    start_workflow,
)
from app.db import SessionLocal
from app.geo import reports
from app.geo.audit import fit, research_task, review_task, schemas, without_repeats
from app.geo.audit_result import ARCHIVE_BYTES, WRONG, Unusable, check_findings, read_report, read_research, unpack
from app.geo.audits import (
    CHECKS,
    DONE,
    FAILED,
    RESEARCH,
    REVIEW,
    RUNNING,
    SKIPPED,
    STOPPED,
    WAITING,
    begin_again,
    customers_of,
    keep_findings,
    step,
)
from app.geo.claims import REPORT_LANGUAGES, Live, names_in
from app.geo.pages import PageText
from app.geo.scan import Scan
from app.geo.source import FOREIGN, is_source
from app.github import GitHubClient, GitHubError, client_for
from app.models import GeoReport, Site
from app.reference import TASK_BYTES, size
from app.versions import lock_site
from app.worker import (
    DISPATCH_TRIES,
    FIND_RUN_TRIES,
    FORCE_CANCEL_AFTER,
    GITHUB_SILENCE,
    RETRYABLE,
    SEE_FILE_TRIES,
    Stopped,
    error_text,
    is_final,
)

logger = logging.getLogger("pass.audit")

POLL_INTERVAL = 5.0  # seconds
# Meanwhile the checks go on. They take a minute or two.
LOOK_FOR_STOP = 2.0
# A file may take a moment to show up after its job is over.
FILE_TRIES = 6
TEXTS_LIMIT = 300_000  # characters of the whole site that are kept while the audit goes on

# The jobs of the workflow, and the file that each leaves: the name on GitHub, and the one in the archive.
JOBS = {RESEARCH: "Research", REVIEW: "Code review"}
NO_REVIEW = "none"  # GitHub wants some text there, and the workflow knows this one
FILES = {RESEARCH: ("pass-research", "research.json"), REVIEW: ("pass-report", "report.json")}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _pause() -> None:
    await asyncio.sleep(POLL_INTERVAL)


async def _save(session: AsyncSession, report: GeoReport, name: str | None = None, /, **changes: Any) -> None:
    """Changes of a step, or without its name of the report's data. SQLAlchemy sees only a new object."""
    data = dict(report.data)
    if name is None:
        data |= changes
    else:
        data["steps"] = [{**s, **changes} if s["id"] == name else s for s in data["steps"]]
    report.data = data
    await session.commit()


async def _end(session: AsyncSession, report: GeoReport, name: str, state: str, error: str | None = None, **more: Any) -> None:
    more.setdefault("finished_at", _now().isoformat())
    await _save(session, report, name, state=state, error=error, **more)


async def _check_stop(session: AsyncSession, report: GeoReport) -> None:
    await session.refresh(report, ["stop_requested_at"])
    await session.commit()  # do not keep a database connection while waiting
    if report.stop_requested_at:
        raise Stopped


# --- The checks ---------------------------------------------------------------------------


async def _unless_stopped(session: AsyncSession, report: GeoReport, work: Coroutine[Any, Any, Any]) -> Any:
    task = asyncio.ensure_future(work)
    try:
        while not (await asyncio.wait({task}, timeout=LOOK_FOR_STOP))[0]:
            await _check_stop(session, report)
        return task.result()
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def _why_closed(found: Scan | None) -> str | None:
    """Why the site could not be read at all. None: it was."""
    if found is None:
        return "Something went wrong in Pass while it was reading the site"
    result = next(r for r in found.results if r.check == "reachable")
    if result.status == "passed":
        return None
    return (result.finding.title if result.finding else result.note) or "The site didn’t open"


def _all_of_it(found: Scan) -> list[dict[str, str]]:
    """What the site says on all of its pages. The menu and the footer only once."""
    left, texts = TEXTS_LIMIT, []
    for page in without_repeats(found.all_texts):
        if len(page.text) > left:
            break
        left -= len(page.text)
        texts.append({"url": page.url, "text": page.text})
    return texts


async def _checks(session: AsyncSession, report: GeoReport, site: Site) -> None:
    """Read the live site. Without its text there is nothing to research, but the code can still be read."""
    await _save(session, report, CHECKS, state=RUNNING, started_at=_now().isoformat())
    await _check_stop(session, report)
    scan_id = await reports.add(session, site)
    work = reports.run(scan_id, language=report.data["language"])
    found: Scan | None = await _unless_stopped(session, report, work)
    error = _why_closed(found)
    failed = [r.finding for r in found.results if r.finding] if found else []
    texts = _all_of_it(found) if found else []
    given = {
        "address": found.address if found else report.data["url"],
        "pages": fit(found.texts, TASK_BYTES) if found else [],
        "texts": texts,
        "checks": [{"check": f.check, "severity": f.severity, "title": f.title} for f in failed],
    }
    compared = {"pages": len(texts), "whole": bool(found and found.whole and len(texts) == len(found.all_texts))}
    await _save(session, report, given=given, compared=compared)
    ours = is_source(client_for(site), site.default_branch, texts, given["address"])
    if (same := await _unless_stopped(session, report, ours)) is not None:
        await _save(session, report, foreign=not same)
        if not same:
            await _end(session, report, REVIEW, SKIPPED, FOREIGN)
    if not given["pages"]:
        why = "the site could not be read" if error else "without JavaScript the pages have no text"
        await _end(session, report, RESEARCH, SKIPPED, f"There was nothing to go by: {why}")
    await _end(session, report, CHECKS, FAILED if error else DONE, error)


# --- The run on GitHub --------------------------------------------------------------------


def branch_of(report: GeoReport) -> str:
    """No such branch exists: by this name Pass finds the run again."""
    again = report.data["round"]
    return f"pass/audit-{report.id.hex[:12]}" + (f"-{again}" if again > 1 else "")


def _live(report: GeoReport) -> Live:
    """All that the live site says, and which places matter there: the owner's words, and what the research has found."""
    data = report.data
    known = data["research"]["market"].get("place_names", []) if step(report, RESEARCH)["state"] == DONE else []
    return Live(data["given"].get("texts", []), [*known, *names_in(data["market"] or "")])


def _inputs(report: GeoReport, auth: str) -> dict[str, str]:
    given = report.data["given"]
    write_in, facts = REPORT_LANGUAGES[report.data.get("write_in", "en")], _live(report).facts
    review = NO_REVIEW
    if step(report, REVIEW)["state"] != SKIPPED:
        review = review_task(given["address"], given["checks"], write_in, facts)
    research, forms = "", schemas()
    if step(report, RESEARCH)["state"] != SKIPPED:
        pages = [PageText(**page) for page in given["pages"]]
        about = (given["address"], pages, customers_of(report), write_in, facts)
        room = TASK_BYTES - size(review) - size(forms) - size(research_task(*about, limit=0))
        research = research_task(*about, limit=room - 500)
    return {
        "mode": "audit",
        "research_task": research,
        "address": given["address"],
        "task": review,
        "schemas": forms,
        "branch": branch_of(report),
        "provider": report.provider or "",
        "auth": auth,
        "model": report.model or "",
        "effort": report.effort or "",
    }


async def _dispatch(session: AsyncSession, gh: GitHubClient, report: GeoReport, base: str, auth: str) -> dict | None:
    """Ask GitHub to start the run; again, while it does not see the workflow file yet."""
    for attempt in range(1, SEE_FILE_TRIES + 1):
        try:
            return await start_workflow(gh, base, _inputs(report, auth))
        except NotSeenYet:
            if attempt == SEE_FILE_TRIES:
                raise
        await _pause()
        await _check_stop(session, report)


async def _start(session: AsyncSession, gh: GitHubClient, report: GeoReport, site: Site) -> None:
    """Start the run, exactly once."""
    if report.dispatched_at is None:
        await _check_stop(session, report)
        try:
            await update_file(session, site)
        except SetupBlocked as exc:
            raise RunFailed(str(exc)) from exc
    details = None
    for attempt in range(DISPATCH_TRIES):
        if report.dispatched_at is not None:
            # GitHub was asked, but the answer got lost. Two runs would use up the limits of the plan twice.
            found = None
            for _ in range(FIND_RUN_TRIES):
                await _pause()
                if found := await find_run(gh, branch_of(report), set()):
                    break
            if found:
                details = {"workflow_run_id": found["id"], "html_url": found["html_url"]}
                break
        await _check_stop(session, report)
        auth = await key_of(session, site, report.provider or "")
        report.dispatched_at = _now()
        await _save(session, report, auth=auth)
        try:
            details = await _dispatch(session, gh, report, site.default_branch, auth)
        except RETRYABLE as exc:
            if is_final(exc) or attempt == DISPATCH_TRIES - 1:
                raise
            logger.warning("Audit %s: dispatch failed: %r", report.id, exc)
        if details:
            break
    if not details:
        raise RunFailed("GitHub didn’t say which run it started. Look in the Actions tab there")
    run_id = details["workflow_run_id"]
    report.run_id, report.run_url = run_id, details["html_url"]
    try:
        await session.commit()
    except Exception:
        # The site was removed in this very moment, so nobody else knows about the run.
        await gh.cancel_run(run_id)
        raise


async def _again(session: AsyncSession, gh: GitHubClient, report: GeoReport, site: Site) -> bool:
    """`_repeat`, also when GitHub is away for a while: after a restart the run may be going on there."""
    since = _now()
    while True:
        try:
            return await _repeat(session, gh, report, site)
        except RETRYABLE as exc:
            await session.rollback()
            for row in (report, site):
                await session.refresh(row)
            if is_final(exc) or _now() - since > GITHUB_SILENCE:
                raise
            logger.warning("Audit %s: can't repeat the run yet: %r", report.id, exc)
        await _pause()


async def _repeat(session: AsyncSession, gh: GitHubClient, report: GeoReport, site: Site) -> bool:
    """“Try again” within the same run. GitHub counts the attempts, so it is asked only once.

    False: it takes a new run.
    """
    wanted, redo = report.data["attempt"], report.data.get("redo")
    if wanted == 1:
        return True
    try:
        run = await gh.get_run(report.run_id)
    except GitHubError as exc:
        if exc.status != 404:
            raise
        return False  # somebody has deleted it
    if (attempt := run.get("run_attempt", 1)) >= wanted:
        return True
    if run["status"] != "completed" or (run["conclusion"] == "success" and not redo):
        # Only Pass had lost sight of it. There is nothing to repeat, just to look at again.
        await _save(session, report, attempt=attempt)
        return True
    await _check_stop(session, report)  # nothing is going on there yet, so there is nothing to cancel
    auth = await key_of(session, site, report.provider or "")
    await session.commit()
    if auth != report.data.get("auth", auth):
        return False  # the run would go on with the other key, and somebody would pay who no longer wants to
    try:
        if redo:
            jobs = await gh.list_run_jobs(report.run_id)
            await gh.rerun_job(next(j["id"] for j in jobs if j["name"] == JOBS[redo]))
        else:
            await gh.rerun(report.run_id, failed_only=any(step(report, name)["state"] == DONE for name in JOBS))
    except GitHubError as exc:
        if not is_final(exc):
            raise
        if redo:
            logger.warning("Audit %s: GitHub does not repeat the job: %r", report.id, exc)
            return False
        raise RunFailed(f"GitHub didn’t repeat the run: {exc.reason or exc}. Run a new audit") from exc
    for _ in range(FILE_TRIES):  # until then it would tell how the last attempt has ended
        if (await gh.get_run(report.run_id)).get("run_attempt", 1) >= wanted:
            return True
        await _pause()
    raise RunFailed("GitHub didn’t repeat the run. Try again in a few minutes")


# What the workflow says when it is about an audit. The rest is the same as for a change: app/claude_run.py.
ABOUT_AUDITS = {
    "timeout": "Claude worked for more than 18 minutes, and the run was stopped. Try again, or choose a "
    "quicker model in the chat and run a new audit",
    "error_max_turns": "Claude took more steps than this audit allows. Try again",
    "error_max_structured_output_retries": WRONG + ". Try again",
    "no_answer": "Claude ended without a report. Try again",
    "too_large": "Claude’s report is larger than Pass takes. Try again",
    "wrong_tools": "Claude Code started with other tools than this audit allows, so its answer was not used. If somebody "
    "has changed the settings of Claude Code in this repository, take that back",
    "secret_found": "The report contained something that looks like a key or a password, so it didn’t leave GitHub",
}


async def _why(gh: GitHubClient, job: dict[str, Any], report: GeoReport, auth: str) -> Reason:
    """Why this job has given nothing, as far as GitHub knows it."""
    if job["conclusion"] in ("cancelled", "timed_out"):
        if job["conclusion"] == "timed_out" or duration(job) >= TIME_LIMIT - TIME_LIMIT_SLACK:
            return Reason(ABOUT_AUDITS["timeout"])
        return Reason("The run was cancelled on GitHub")
    try:
        log = await gh.job_log(job["id"])
    except (GitHubError, AuthError, httpx.HTTPError) as exc:
        logger.warning("Audit %s: can't read why it failed: %r", report.id, exc)
        return explain("", report, auth)
    if NO_TOKEN.search(log):
        return explain("no_key", report, auth)
    said = [word for word, _ in REASON.findall(log)]
    word = said[-1] if said else ""
    if word in ABOUT_AUDITS:
        return Reason(ABOUT_AUDITS[word])
    kind = MEANING.get(word, word)
    why = explain(kind, report, auth)
    # “Try again” would take the same model.
    return replace(why, text=f"{why.text} in the chat and run a new audit") if kind == "no_model" else why


async def _file(gh: GitHubClient, report: GeoReport, name: str) -> dict[str, Any] | None:
    """What the job has left. None: GitHub does not have it yet."""
    artifact, inside = FILES[name]
    found = next((a for a in await gh.list_artifacts(report.run_id) if a["name"] == artifact and not a["expired"]), None)
    if found is None:
        return None
    archive = await gh.download_artifact(found["id"], ARCHIVE_BYTES)
    if archive is None:
        raise Unusable(ABOUT_AUDITS["too_large"])
    return await asyncio.to_thread(unpack, archive, inside)


async def _take(
    session: AsyncSession,
    gh: GitHubClient,
    report: GeoReport,
    name: str,
    found: dict[str, Any],
    started_at: str | None,
    finished_at: str | None,
) -> None:
    """Check what an agent has answered, and keep it."""
    # Kept with what was found: when the step is repeated, the old answer is still shown.
    made = {"made_at": finished_at or _now().isoformat(), "run_url": report.run_url}
    if name == RESEARCH:
        given, language = report.data["given"], report.data.get("write_in", "en")
        research = await asyncio.to_thread(
            read_research, found, given["address"], given.get("texts", []), report.data["market"] or "", language
        )
        await _save(session, report, **research, research_made=made)
        return
    commit, answer = await asyncio.to_thread(read_report, found)
    # Of another audit, or of an earlier try, it would not be the research that this agent was given.
    data = report.data
    given = step(report, RESEARCH)["state"] == DONE
    sources = {url for s in data["searches"] for url in s["urls"]} | set(data["pages"]) if given else set()
    findings = await check_findings(gh, commit, answer["findings"], sources)
    live, language = await asyncio.to_thread(_live, report), data.get("write_in", "en")
    findings = [right for f in findings if (right := live.holds(f, language))]
    await lock_site(session, report.site_id)
    read_at = datetime.fromisoformat(started_at) if started_at else report.dispatched_at or _now()
    await keep_findings(session, report, findings, read_at)
    report.commit_sha = commit
    kept = {
        "summary": live.honest(answer["summary"], language),
        "understood": live.understood(answer["understood"]),
        "questions_to_test": answer["questions_to_test"],
    }
    left_out = len(answer["findings"]) - len(findings)
    await _save(session, report, report=kept | made, read_at=read_at.isoformat(), left_out=left_out)


async def _note(
    session: AsyncSession, gh: GitHubClient, report: GeoReport, site: Site, jobs: list[dict[str, Any]], tries: dict[str, int]
) -> bool:
    """Bring the steps up to date with GitHub's jobs, in their order. False: a file is still missing."""
    for name, title in JOBS.items():
        known = step(report, name)
        job = next((j for j in jobs if j["name"] == title), None)
        if job is None or known["state"] not in (WAITING, RUNNING):
            continue
        times = {"started_at": job.get("started_at"), "finished_at": job.get("completed_at")}
        conclusion = job.get("conclusion")
        if job["status"] != "completed":
            if job["status"] == "in_progress" and known["state"] == WAITING:
                await _save(session, report, name, state=RUNNING, started_at=times["started_at"])
        elif conclusion == "success":
            try:
                found = await _file(gh, report, name)
                if found is None:
                    tries[name] = tries.get(name, 0) + 1
                    if tries[name] < FILE_TRIES:
                        return False  # without the research nothing can be said about the sources of the review
                    raise Unusable("GitHub doesn’t have the report of this step any more")
                await _take(session, gh, report, name, found, **times)
            except Unusable as exc:
                logger.warning("Audit %s: %s can't be used: %r", report.id, name, exc.__cause__ or exc)
                await _end(session, report, name, FAILED, str(exc), **times, conclusion=conclusion)
            else:
                await _end(session, report, name, DONE, **times, conclusion=conclusion)
        elif conclusion == "skipped" or report.stop_requested_at:
            pass  # it has not begun, or was stopped with the rest: the end of the run says which
        else:
            auth = report.data.get("auth") or await key_of(session, site, report.provider or "")
            await session.commit()
            why = await _why(gh, job, report, auth)
            if why.key_problem:
                await forget_key(session, site, report.provider or "", why.key_problem, report.dispatched_at or _now())
            await _end(session, report, name, FAILED, why.text, **times, conclusion=conclusion)
    return True


async def _follow(session: AsyncSession, gh: GitHubClient, report: GeoReport, site: Site) -> None:
    """Until GitHub says that the run is over. Cancel it if the person wants that."""
    cancelled = False
    silent_since: datetime | None = None
    tries: dict[str, int] = {}
    while True:
        await session.refresh(report, ["stop_requested_at"])
        await session.commit()
        stop = report.stop_requested_at
        try:
            if stop and (not cancelled or _now() - stop > FORCE_CANCEL_AFTER):
                try:
                    await gh.cancel_run(report.run_id, force=cancelled)
                except GitHubError as exc:
                    if exc.status != 409:  # 409: it is over already
                        raise
                cancelled = True
            run = await gh.get_run(report.run_id)
            jobs = await gh.list_run_jobs(report.run_id)
            complete = await _note(session, gh, report, site, jobs, tries)
            if run["status"] == "completed" and any(j["status"] != "completed" for j in jobs if j["name"] in JOBS.values()):
                # The list of the jobs is a little behind.
                tries["jobs"] = tries.get("jobs", 0) + 1
                complete = complete and tries["jobs"] >= FILE_TRIES
            silent_since = None
        except RETRYABLE as exc:
            await session.rollback()
            for row in (report, site):
                await session.refresh(row)
            silent_since = silent_since or _now()
            if is_final(exc) or _now() - silent_since > GITHUB_SILENCE:
                raise
            logger.warning("Audit %s: poll failed: %r", report.id, exc)
        else:
            if run["status"] == "completed" and complete:
                if stop:
                    raise Stopped
                return
        await _pause()


async def _clean_up(gh: GitHubClient, report: GeoReport) -> None:
    """Anyone can download the files of a run in a public repository. Pass has them, so GitHub need not.

    Not while the review has given nothing: “Try again” needs what the research has found, or the report itself.
    """
    last = RESEARCH if step(report, REVIEW)["state"] == SKIPPED else REVIEW
    if report.run_id is None or step(report, last)["state"] != DONE:
        return
    try:
        for artifact in await gh.list_artifacts(report.run_id):
            if artifact["name"] in [name for name, _ in FILES.values()]:
                await gh.delete_artifact(artifact["id"])
    except (GitHubError, AuthError, httpx.HTTPError) as exc:
        logger.warning("Audit %s: its files stay on GitHub for a day: %r", report.id, exc)


# --- All of it ----------------------------------------------------------------------------


async def _finish(session: AsyncSession, report: GeoReport, exc: Exception | None) -> None:
    """Every step gets an end, and so does the audit."""
    # If everything was over before GitHub heard of it, nothing was stopped.
    stopped = isinstance(exc, Stopped) and any(s["state"] in (WAITING, RUNNING) for s in report.data["steps"])
    now = _now().isoformat()
    steps = []
    error = None if exc is None or isinstance(exc, Stopped) else error_text(exc)
    for s in report.data["steps"]:
        if s["state"] in (WAITING, RUNNING):
            why = None if stopped else error or "It did not begin on GitHub"
            s = {**s, "state": STOPPED if stopped else FAILED, "error": why, "finished_at": now}
            error = error or why
        steps.append(s)
    bad = [s for s in steps if s["state"] == FAILED]
    report.data = {**report.data, "steps": steps}
    if stopped:
        report.status = STOPPED
    elif bad:
        report.status, report.error = FAILED, bad[0]["error"]
    else:
        report.status = DONE
        report.data = {key: value for key, value in report.data.items() if key != "given"}
    report.finished_at = _now()
    await session.commit()


async def run_audit_job(report_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        row = (
            await session.execute(select(GeoReport, Site).join(Site).where(GeoReport.id == report_id))
        ).one_or_none()
        if row is None:
            logger.info("Audit %s is gone: its site was removed", report_id)
            return
        report, site = row.GeoReport, row.Site
        gh = client_for(site)
        failure: Exception | None = None
        try:
            if step(report, CHECKS)["state"] in (WAITING, RUNNING):
                await _checks(session, report, site)
            if report.run_id is not None and not await _again(session, gh, report, site):
                begin_again(report, tuple(JOBS))
                await session.commit()
            if report.run_id is None:
                await _start(session, gh, report, site)
            await _follow(session, gh, report, site)
        except Exception as exc:
            await session.rollback()
            if await session.scalar(select(GeoReport.id).where(GeoReport.id == report_id)) is None:
                logger.info("Audit %s is gone: its site was removed", report_id)
                return
            if not isinstance(exc, (Stopped, RunFailed)):
                logger.exception("Audit %s failed", report_id)
            failure = exc
        try:
            await session.refresh(report)
            await session.commit()
            # First: once the audit is over it can be repeated, and nobody can do that while this job is not done.
            await _clean_up(gh, report)
            await _finish(session, report, failure)
        except Exception:
            logger.exception("Failed to record the end of audit %s", report_id)
            return
