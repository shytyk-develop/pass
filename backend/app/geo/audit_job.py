"""The work of an audit: the checks of the live site, then one run on GitHub with two agents, one after the other.

With a key of Olostep there are two short jobs before them: an agent writes the questions of the customers, if the site has
none yet, and a script asks Google. Then the AI assistants are asked too, in runs of their own: app/geo/answers_job.py.

It can be cut off at any point and run again: it goes by what the database and GitHub say (app/jobs.py picks it up).
A step that is done is never lost. What it has given is saved at once, and whatever fails after it, it stays.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Callable, Coroutine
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
    when_there,
)
from app.db import SessionLocal
from app.geo import answers, reports
from app.geo.audit import fit, olostep_inputs, research_task, review_task, schemas, without_repeats
from app.geo.audit_result import ARCHIVE_BYTES, NOBODY, WRONG, Unusable, check_findings, other_people, read_report, read_research, unpack
from app.geo.audits import (
    CHECKS,
    DONE,
    EXTRA,
    FAILED,
    GOOGLE,
    QUESTIONS,
    RESEARCH,
    REVIEW,
    RUNNING,
    SKIPPED,
    STOPPED,
    WAITING,
    begin_again,
    customers_of,
    hidden_findings,
    keep_findings,
    on_github,
    step,
)
from app.geo.claims import REPORT_LANGUAGES, Live, names_in
from app.geo.hidden import for_the_agent
from app.geo.olostep import KEY, KEY_PROBLEM, WHY, known_google, read_google
from app.geo.pages import PageText
from app.geo.questions import keep, read_questions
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
    NEW_RUN,
    RETRYABLE,
    SEE_FILE_TRIES,
    Stopped,
    error_text,
    is_final,
    artifact_of,
    cancel_run,
    jobs_of,
    run_of,
)

logger = logging.getLogger("pass.audit")

POLL_INTERVAL = 5.0  # seconds
# Meanwhile the checks go on. They take a minute or two.
LOOK_FOR_STOP = 2.0
# A file may take a moment to show up after its job is over.
FILE_TRIES = 6
TEXTS_LIMIT = 300_000  # characters of the whole site that are kept while the audit goes on

# The jobs of the workflow, and the file that each leaves: the name on GitHub, and the one in the archive.
JOBS = {QUESTIONS: "Questions", GOOGLE: "Google", RESEARCH: "Research", REVIEW: "Code review"}
NO_REVIEW = "none"  # GitHub wants some text there, and the workflow knows this one
FILES = {
    QUESTIONS: ("pass-questions", "questions.json"), GOOGLE: ("pass-google", "google.json"),
    RESEARCH: ("pass-research", "research.json"), REVIEW: ("pass-report", "report.json"),
}  # fmt: skip


# How another job begins: app/jobs.py.
Start = Callable[[uuid.UUID], None]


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
    await _save(session, report, given=given, address=given["address"], compared=compared)
    ours = is_source(client_for(site), site.default_branch, texts, given["address"])
    if (same := await _unless_stopped(session, report, ours)) is not None:
        await _save(session, report, foreign=not same)
        if not same:
            await _end(session, report, REVIEW, SKIPPED, FOREIGN)
    if not given["pages"]:
        why = "the site could not be read" if error else "without JavaScript the pages have no text"
        nothing = f"There was nothing to go by: {why}"
        await _end(session, report, RESEARCH, SKIPPED, nothing)
        if not report.data.get("asked"):
            for name in EXTRA:
                await _end(session, report, name, SKIPPED, nothing)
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


def _wants(report: GeoReport, name: str) -> bool:
    return step(report, name)["state"] in (WAITING, RUNNING)


def _inputs(report: GeoReport, auth: str, hidden: list[dict[str, Any]]) -> dict[str, str]:
    data = report.data
    given = data.get("given") or {"address": data["address"], "pages": [], "checks": []}  # only Google is asked once more
    write_in, facts = REPORT_LANGUAGES[data.get("write_in", "en")], _live(report).facts if "given" in data else {}
    review = review_task(given["address"], given["checks"], write_in, facts, hidden) if _wants(report, REVIEW) else NO_REVIEW
    extra = any(_wants(report, name) for name in EXTRA)
    forms = schemas(questions=_wants(report, QUESTIONS))
    about = (given["address"], [PageText(**page) for page in given["pages"]], customers_of(report), write_in, facts)
    whole = {"research_task": ""}
    if extra:
        some = olostep_inputs(*about, questions=data.get("asked"), limit=0)
        known = known_google(data.get("paid") or data.get("google"))
        room = TASK_BYTES - size(review) - size(forms) - sum(map(size, some.values())) - size(json.dumps(known, ensure_ascii=False))
        whole = olostep_inputs(*about, questions=data.get("asked"), limit=max(0, room - 500))
        settings = json.loads(whole["olostep"]) | known
        whole["olostep"] = json.dumps(settings, ensure_ascii=False)
        if not _wants(report, RESEARCH):
            whole |= {"research_task": "", **({} if _wants(report, QUESTIONS) else {"site": ""})}
    elif _wants(report, RESEARCH):
        room = TASK_BYTES - size(review) - size(forms) - size(research_task(*about, limit=0))
        whole["research_task"] = research_task(*about, limit=room - 500)
    return {
        "mode": "audit",
        **whole,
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
    hidden = for_the_agent((check, data) for _, check, data in await hidden_findings(session, report))
    await session.commit()  # do not keep a database connection while asking GitHub
    for attempt in range(1, SEE_FILE_TRIES + 1):
        try:
            return await start_workflow(gh, base, _inputs(report, auth, hidden))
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
            jobs = await jobs_of(gh, report.run_id)
            await gh.rerun_job(next(j["id"] for j in jobs if j["name"] == JOBS[redo]))
        else:
            await gh.rerun(report.run_id, failed_only=any(step(report, name)["state"] == DONE for name in on_github(report)))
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


# The short jobs have limits of their own.
TOO_LONG = {QUESTIONS: "Claude took too long to write the questions", GOOGLE: WHY["olostep_slow"]}


async def _why(gh: GitHubClient, job: dict[str, Any], report: GeoReport, name: str, auth: str) -> Reason:
    """Why this job has given nothing, as far as GitHub knows it."""
    if job["conclusion"] == "timed_out" and name in TOO_LONG:
        return Reason(TOO_LONG[name])
    if job["conclusion"] in ("cancelled", "timed_out"):
        if job["conclusion"] == "timed_out" or duration(job) >= TIME_LIMIT - TIME_LIMIT_SLACK:
            return Reason(ABOUT_AUDITS["timeout"])
        return Reason("The run was cancelled on GitHub")
    try:
        log = await when_there(lambda: gh.job_log(job["id"]), _pause)
    except (GitHubError, AuthError, httpx.HTTPError) as exc:
        logger.warning("Audit %s: can't read why it failed: %r", report.id, exc)
        return explain("", report, auth)
    if NO_TOKEN.search(log):
        return explain("no_key", report, auth)
    said = [word for word, _ in REASON.findall(log)]
    word = said[-1] if said else ""
    if word in WHY and word not in ABOUT_AUDITS:  # about the key of Olostep, and not about that of the agent
        return Reason(WHY[word], KEY_PROBLEM.get(word))
    if word in ABOUT_AUDITS:
        return Reason(ABOUT_AUDITS[word])
    kind = MEANING.get(word, word)
    why = explain(kind, report, auth)
    # “Try again” would take the same model.
    return replace(why, text=f"{why.text} in the chat and run a new audit") if kind == "no_model" else why


async def _file(gh: GitHubClient, report: GeoReport, name: str) -> dict[str, Any] | None:
    """What the job has left. None: GitHub does not have it yet."""
    artifact, inside = FILES[name]
    found, archive = await artifact_of(gh, report.run_id, artifact, ARCHIVE_BYTES)
    if not found:
        return None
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
    """Check what a job has brought, and keep it."""
    # Kept with what was found: when the step is repeated, the old answer is still shown.
    made = {"made_at": finished_at or _now().isoformat(), "run_url": report.run_url}
    if name == QUESTIONS:
        await _save(session, report, asked=read_questions(found))
        return
    if name == GOOGLE:
        data = report.data
        if not data.get("asked"):
            raise Unusable("There are no questions that these results belong to")
        google = read_google(found, data["asked"]["questions"], data["address"], data["country"], data["language"])
        some = any(one["state"] != "failed" for one in google["searches"])
        # With nothing in it, it does not take the place of older results. It only says what is paid for.
        await _save(session, report, **({"google": google, "paid": None} if some else {"paid": google}))
        return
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
    others = other_people(data["research"]["questions"], data["searches"], data["pages"]) if given else NOBODY
    findings = await check_findings(gh, commit, answer["findings"], sources, others)
    live, language = await asyncio.to_thread(_live, report), data.get("write_in", "en")
    findings = [right for f in findings if (right := live.holds(f, language))]
    still = await _still_there(session, gh, report, commit)
    await lock_site(session, report.site_id)
    read_at = datetime.fromisoformat(started_at) if started_at else report.dispatched_at or _now()
    await keep_findings(session, report, findings, read_at, still)
    report.commit_sha = commit
    kept = {
        "summary": live.honest(answer["summary"], language),
        "understood": live.understood(answer["understood"]),
        "questions_to_test": [text for text in answer["questions_to_test"] if not others.asks(text)],
    }
    left_out = len(answer["findings"]) - len(findings)
    await _save(session, report, report=kept | made, read_at=read_at.isoformat(), left_out=left_out)


async def _still_there(session: AsyncSession, gh: GitHubClient, report: GeoReport, commit: str) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """Where the hidden findings are in this code. An empty list: their words are gone."""
    hidden = await hidden_findings(session, report)
    await session.commit()  # do not keep a database connection while asking GitHub
    # Only their places are looked at, so it does not matter what they are about.
    places = [{"id": id, "check": "", "places": data["places"]} for id, _, data in hidden]
    there = {f["id"]: f["places"] for f in await check_findings(gh, commit, places, set())}
    return {id: there.get(id, []) for id, _, _ in hidden}


ASKS_GOOGLE = "Ask Google"  # the step of the workflow that has the key


async def _keep_paid(session: AsyncSession, gh: GitHubClient, report: GeoReport, job: dict[str, Any], tries: dict[str, int]) -> bool:
    """What Google's job has got before it failed or was stopped: it is paid for, so another try reads it.

    False: its file has yet to show up. If the key was never used, there is nothing to wait for.
    """
    if "paid" in tries or not any(s.get("name") == ASKS_GOOGLE and s.get("conclusion") != "skipped" for s in job.get("steps") or []):
        return True
    try:
        if found := await _file(gh, report, GOOGLE):
            await _take(session, gh, report, GOOGLE, found, None, None)
        else:
            tries["looked"] = tries.get("looked", 0) + 1
            if tries["looked"] < FILE_TRIES:
                return False
    except Unusable as exc:
        logger.warning("Audit %s: what Google's job has left can't be used: %r", report.id, exc.__cause__ or exc)
    tries["paid"] = 1
    return True


async def _ask_assistants(session: AsyncSession, report: GeoReport, site: Site, start: Start) -> None:
    """Once the questions are there and the run goes on, the AI assistants are asked too. Once for each audit."""
    data = report.data
    if not data.get("olostep") or not data.get("asked") or "answers" in data or report.stop_requested_at:
        return
    await lock_site(session, site.id)
    await session.refresh(site)
    # Stop takes the same lock. Whoever has pressed it a moment ago wants nobody to be asked.
    await session.refresh(report, ["stop_requested_at"])
    if report.stop_requested_at:
        await session.commit()
        return
    asking = None
    if site.production_url == data["url"]:
        if step(report, QUESTIONS) in data["steps"] and (site.country, site.language) == (data["country"], data["language"]):
            keep(site, data["asked"]["names"], data["asked"]["questions"])
        asking = await answers.begin(session, site, data["asked"], data["country"], data["language"])
    # Another measurement may be going on. Then this audit has none.
    await _save(session, report, answers=str(asking.id) if asking else None)
    if asking:
        start(asking.id)


async def _note(
    session: AsyncSession, gh: GitHubClient, report: GeoReport, site: Site, jobs: list[dict[str, Any]], tries: dict[str, int]
) -> bool:
    """Bring the steps up to date with GitHub's jobs, in their order. False: a file is still missing."""
    for name, title in ((name, JOBS[name]) for name in on_github(report)):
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
            # It has not begun, or was stopped with the rest: the end of the run says which.
            if name == GOOGLE and not await _keep_paid(session, gh, report, job, tries):
                return False
        elif name == GOOGLE and not await _keep_paid(session, gh, report, job, tries):
            return False
        else:
            auth = report.data.get("auth") or await key_of(session, site, report.provider or "")
            await session.commit()
            why = await _why(gh, job, report, name, auth)
            if why.key_problem:
                whose = KEY if why.text in WHY.values() else report.provider or ""
                await forget_key(session, site, whose, why.key_problem, report.dispatched_at or _now())
            await _end(session, report, name, FAILED, why.text, **times, conclusion=conclusion)
    return True


async def _follow(session: AsyncSession, gh: GitHubClient, report: GeoReport, site: Site, start: Start) -> None:
    """Until GitHub says that the run is over. Cancel it if the person wants that."""
    cancelled = False
    silent_since: datetime | None = None
    tries: dict[str, int] = {}
    while True:
        await session.refresh(report, ["stop_requested_at"])
        await session.commit()
        stop = report.stop_requested_at
        new = report.dispatched_at is not None and _now() - report.dispatched_at < NEW_RUN
        try:
            if stop and (not cancelled or _now() - stop > FORCE_CANCEL_AFTER):
                await cancel_run(gh, report.run_id, cancelled, new)
                cancelled = True
            run = await run_of(gh, report.run_id, new)
            jobs = await jobs_of(gh, report.run_id)
            complete = await _note(session, gh, report, site, jobs, tries)
            await _ask_assistants(session, report, site, start)
            if run["status"] == "completed" and (not jobs or any(j["status"] != "completed" for j in jobs if j["name"] in JOBS.values())):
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
    last = next((name for name in (REVIEW, RESEARCH, GOOGLE) if step(report, name)["state"] != SKIPPED), None)
    if report.run_id is None or (last != GOOGLE and step(report, last or REVIEW)["state"] != DONE):
        return
    # A research that has failed is repeated in this run, and begins with these two.
    kept = () if step(report, RESEARCH)["state"] in (DONE, SKIPPED) else EXTRA
    names = [file for step_id, (file, _) in FILES.items() if step_id not in kept]
    try:
        for artifact in await gh.list_artifacts(report.run_id):
            if artifact["name"] in names:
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
            why = None if stopped else error or ("There were no questions to ask" if s["id"] == GOOGLE else "It did not begin on GitHub")
            s = {**s, "state": STOPPED if stopped else FAILED, "error": why, "finished_at": now}
            error = error or (why if s["id"] not in EXTRA else None)
        steps.append(s)
    bad = [s for s in steps if s["state"] == FAILED and s["id"] not in EXTRA]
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


async def run_audit_job(report_id: uuid.UUID, start: Start = lambda _: None) -> None:
    """`start`: begins the work on the AI answers. Without it app/jobs.py finds them later."""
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
                begin_again(report, on_github(report))
                await session.commit()
            if report.run_id is None:
                await _start(session, gh, report, site)
            await _follow(session, gh, report, site, start)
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
