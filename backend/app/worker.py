"""Background jobs.

run_request_job: branch → an agent in GitHub Actions → preview → review.
run_ship_job: pull request → squash merge → production deployment → live. Going back to a version
(app/restore.py) is only this, with a commit that Pass makes itself.

Each job works in the repository of the request's site, with the token of the site's user. Either
can be cut off at any point and run again: it goes by what the database and GitHub say.
app/jobs.py starts the jobs and picks them up after a restart.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.agent_setup import SetupBlocked, forget_key, key_of, update_file
from app.auth import AuthError, GitHubLoginRequired, GitHubUnavailable
from app.claude_run import (
    NothingChanged,
    NotSeenYet,
    RunFailed,
    dispatch,
    find_run,
    task_for,
    why_failed,
)
from app.db import SessionLocal
from app.geo.fix import with_findings
from app.github import GitHubClient, GitHubError, client_for
from app.models import AgentRun, Event, Request, RequestStatus, Site
from app.providers import CLAUDE, agent_name
from app.reference import draft_reference, published_reference
from app.restore import Mismatch, SiteMoved, check_result, make_commit

logger = logging.getLogger("pass.worker")

# GitHub is never asked about the same thing more often than this.
POLL_INTERVAL = 5.0  # seconds

DISPATCH_TRIES = 3
FIND_RUN_TRIES = 3  # a new run may take a moment to show up in the list
SEE_FILE_TRIES = 6  # and so may a workflow file that was just merged
GITHUB_SILENCE = timedelta(minutes=10)  # how long GitHub may be unreachable during a run
NEW_RUN = timedelta(minutes=2)  # so long GitHub may say of a run that it has just started: there is none
FORCE_CANCEL_AFTER = timedelta(minutes=1)

PREVIEW_TIMEOUT = 180.0  # seconds

PRODUCTION_TIMEOUT = 300.0  # seconds
MERGEABLE_POLLS = 6


# What a failed call to GitHub raises, when trying again may help.
RETRYABLE = (GitHubError, GitHubUnavailable, httpx.HTTPError)


class NotReady(GitHubError):
    """GitHub has begun with it, and cannot show this yet. Without a status, so asking again helps: see `is_final`."""

    def __init__(self, what: str) -> None:
        super().__init__(what, reason=what)


async def run_of(gh: GitHubClient, run_id: int, new: bool) -> dict:
    """`new`: it was started a moment ago, so that it cannot be found does not mean that somebody has deleted it."""
    try:
        return await gh.get_run(run_id)
    except GitHubError as exc:
        if exc.status == 404 and new:
            raise NotReady("the run was started, but GitHub doesn’t show it yet") from exc
        raise


async def jobs_of(gh: GitHubClient, run_id: int) -> list[dict]:
    """Only for a run that is there: then a list that is not only has to be waited for."""
    try:
        return await gh.list_run_jobs(run_id)
    except GitHubError as exc:
        if exc.status == 404:
            raise NotReady("the run is there, but GitHub doesn’t show its jobs yet") from exc
        raise


async def cancel_run(gh: GitHubClient, run_id: int, force: bool, new: bool) -> None:
    try:
        await gh.cancel_run(run_id, force=force)
    except GitHubError as exc:
        if exc.status == 404 and new:
            raise NotReady("the run was started, but GitHub can’t stop it yet") from exc
        if exc.status != 409:  # 409: it is over already
            raise


async def artifact_of(gh: GitHubClient, run_id: int, name: str, limit: int) -> tuple[bool, bytes | None]:
    """Whether the run has left this file, and the file, or None if it is too large. A list or a file that GitHub does
    not show yet is one that is not there: whoever asks looks again, and gives up after a while."""
    try:
        found = next((a for a in await gh.list_artifacts(run_id) if a["name"] == name and not a["expired"]), None)
        return (True, await gh.download_artifact(found["id"], limit)) if found else (False, None)
    except GitHubError as exc:
        if exc.status == 404:
            return False, None
        raise


class Stopped(Exception):
    """The user pressed Stop."""


async def _pause() -> None:
    await asyncio.sleep(POLL_INTERVAL)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _load(session, request_id: uuid.UUID) -> tuple[Request, Site] | None:
    row = (
        await session.execute(
            select(Request, Site).join(Site).where(Request.id == request_id)
        )
    ).one_or_none()
    if row is None:
        logger.error("Request %s not found, or its site was removed", request_id)
        return None
    return row.Request, row.Site


async def _add_event(
    session,
    request_id: uuid.UUID,
    source: str,
    text: str,
    level: str = "info",
) -> None:
    session.add(Event(request_id=request_id, source=source, text=text, level=level))
    await session.commit()


async def _add_event_once(
    session: AsyncSession, request_id: uuid.UUID, since: datetime | None, text: str
) -> None:
    """Skipped if the same was recorded after `since`: by this job, before a restart."""
    known = select(Event.id).where(Event.request_id == request_id, Event.text == text)
    if since:
        known = known.where(Event.ts >= since)
    if await session.scalar(known.limit(1)) is None:
        await _add_event(session, request_id, "pass", text)
    else:
        await session.commit()


async def _set_status(session, req: Request, status: RequestStatus) -> None:
    req.status = status
    await session.commit()


async def _find_deployment(gh: GitHubClient, branch: str, commit_sha: str) -> dict | None:
    """Newest deployment of commit_sha.

    Every committed file triggers its own deployment, so one for an earlier commit must not
    count. Some integrations set the deployment's ref to the commit instead of the branch,
    hence the lookup by sha when the branch has none.
    """
    deployments = await gh.list_deployments(ref=branch)
    if not deployments:
        deployments = await gh.list_deployments(sha=commit_sha)
    return next((d for d in deployments if d["sha"] == commit_sha), None)


async def _find_production_deployment(gh: GitHubClient, commit_sha: str) -> dict | None:
    """Newest production deployment of commit_sha.

    Looked up by sha, not by ref: Vercel sets the deployment's ref to the commit, so filtering
    by the branch finds nothing. A preview of the same commit must not count as live. The
    environment is "Production", or "Production – project" when several projects share the repo.
    """
    deployments = await gh.list_deployments(sha=commit_sha)
    return next(
        (
            d
            for d in deployments
            if d.get("production_environment")
            or (d.get("environment") or "").lower().startswith("production")
        ),
        None,
    )


async def _wait_for_deployment(
    gh: GitHubClient,
    find: Callable[[], Awaitable[dict | None]],
    label: str,
    timeout: float,
    check: Callable[[], Awaitable[None]] | None = None,
    on_start: Callable[[dict], Awaitable[None]] | None = None,
) -> str:
    """Poll GitHub until the deployment `find` returns succeeds. Returns its URL.

    `check` runs before every poll and may raise to end the waiting. `on_start` gets the first
    deployment that is seen before it is ready.
    """
    last_error: Exception | None = None
    started = False
    try:
        async with asyncio.timeout(timeout):
            while True:
                if check:
                    await check()
                try:
                    deployment = await find()
                    statuses = (
                        await gh.list_deployment_statuses(deployment["id"]) if deployment else []
                    )
                    last_error = None
                except RETRYABLE as exc:
                    # One failed poll should not fail the request; report it if it persists.
                    logger.warning("%s poll failed: %r", label, exc)
                    last_error = exc
                    deployment, statuses = None, []

                if statuses:
                    latest = statuses[0]
                    url = latest.get("environment_url") or latest.get("target_url")
                    if latest["state"] == "success" and url:
                        return url
                    if latest["state"] in ("failure", "error"):
                        reason = latest.get("description") or latest["state"]
                        raise RuntimeError(f"{label} deployment failed: {reason}")
                if deployment and on_start and not started:
                    started = True
                    await on_start(deployment)

                await _pause()
    except TimeoutError:
        detail = f" · last error: {last_error!r}" if last_error else ""
        raise RuntimeError(
            f"{label} was not ready after {timeout:.0f}s{detail}"
        ) from last_error


async def wait_for_preview(
    gh: GitHubClient,
    branch: str,
    commit_sha: str,
    check: Callable[[], Awaitable[None]],
    on_start: Callable[[dict], Awaitable[None]],
) -> str:
    """Wait for the draft commit's deployment. Returns the preview URL."""
    return await _wait_for_deployment(
        gh,
        lambda: _find_deployment(gh, branch, commit_sha),
        "Preview",
        PREVIEW_TIMEOUT,
        check,
        on_start,
    )


async def wait_for_production(gh: GitHubClient, commit_sha: str) -> str:
    """Wait for the merge commit's production deployment. Returns its URL."""
    return await _wait_for_deployment(
        gh, lambda: _find_production_deployment(gh, commit_sha), "Production", PRODUCTION_TIMEOUT
    )


# --- A request: an agent makes a draft ----------------------------------------------------


async def _check_stop(session: AsyncSession, run: AgentRun) -> None:
    await session.refresh(run, ["stop_requested_at"])
    await session.commit()  # do not keep a database connection while waiting
    if run.stop_requested_at:
        raise Stopped


async def _task(
    session: AsyncSession, gh: GitHubClient, req: Request, runs: list[AgentRun], site: Site
) -> str:
    """What the agent is told, with what it needs to know about findings and earlier changes."""
    task = await with_findings(session, task_for(req, runs), req.id, site, later=len(runs) > 1)
    if runs[-1].updates_draft:
        return task + await draft_reference(gh, task, site.default_branch, req.draft_sha)
    if len(runs) > 1:
        return task
    try:
        return task + await published_reference(session, gh, task, req.site_id)
    except (*RETRYABLE, AuthError) as exc:
        logger.warning("Request %s: no earlier changes for the agent: %r", req.id, exc)
        await session.commit()
        return task


async def _dispatch(
    session: AsyncSession,
    gh: GitHubClient,
    req: Request,
    run: AgentRun,
    task: str,
    base: str,
    auth: str,
) -> dict | None:
    """Ask GitHub to start the run; again, while it does not see the workflow file yet."""
    for attempt in range(1, SEE_FILE_TRIES + 1):
        try:
            return await dispatch(gh, base, run, req.branch, task, auth)
        except NotSeenYet as exc:
            if attempt == SEE_FILE_TRIES:
                raise
            logger.info("Request %s: %s", req.id, exc)
        await _pause()
        await _check_stop(session, run)


async def _put_on_site(gh: GitHubClient, req: Request, base: str) -> str:
    """Make the draft's branch the site as it is now, for the agent to do the draft again.

    The new commit follows both the draft and the site, so the two cannot be in conflict any more.
    """
    now = await gh.get_ref_sha(base)
    tree = (await gh.get_commit(now))["tree"]["sha"]
    sha = await gh.create_commit(f"pass: start again from {base}", tree, [req.draft_sha, now])
    await gh.reset_branch(req.branch, sha)
    return sha


async def _start_run(session: AsyncSession, gh: GitHubClient, req: Request, site: Site) -> None:
    """Start the request's latest run on GitHub, exactly once."""
    base = site.default_branch
    runs = list(
        await session.scalars(
            select(AgentRun).where(AgentRun.request_id == req.id).order_by(AgentRun.created_at)
        )
    )
    run = runs[-1]
    if run.dispatched_at is None:
        await _check_stop(session, run)
        try:
            updated = await update_file(session, site)
        except SetupBlocked as exc:
            raise RunFailed(str(exc)) from exc
        if updated:
            await _add_event(session, req.id, "pass", "Updated Pass’s file in the repository")
            await _check_stop(session, run)
        if req.branch is None:
            branch = f"pass/req-{req.id.hex[:12]}"
            await _add_event(session, req.id, "pass", f"Creating branch {branch} from {base}")
            await gh.create_branch(branch, await gh.get_ref_sha(base))
            req.branch = branch
        if req.draft_sha is None and req.preview_url:
            # A draft from before Pass kept its commit.
            req.draft_sha = await gh.get_ref_sha(req.branch)
        if run.updates_draft:
            run.base_sha = await _put_on_site(gh, req, base)
        else:
            run.base_sha = await gh.get_ref_sha(req.branch)
        await session.commit()

    known = {r.workflow_run_id for r in runs if r.workflow_run_id}
    details = task = None
    for attempt in range(DISPATCH_TRIES):
        if run.dispatched_at is not None:
            # GitHub was asked, but the answer got lost. Two runs would write to one branch.
            for _ in range(FIND_RUN_TRIES):
                await _pause()
                found = await find_run(gh, req.branch, known)
                if found:
                    break
            if found:
                details = {"workflow_run_id": found["id"], "html_url": found["html_url"]}
                break
        task = task or await _task(session, gh, req, runs, site)
        await _check_stop(session, run)
        run.dispatched_at = _now()
        if run.model is None:  # queued before Pass was updated
            usual = CLAUDE.find(CLAUDE.model)
            run.model, run.effort = usual.id, usual.effort
        auth = await key_of(session, site, run.provider)
        await session.commit()
        try:
            details = await _dispatch(session, gh, req, run, task, base, auth)
        except RETRYABLE as exc:
            if is_final(exc) or attempt == DISPATCH_TRIES - 1:
                raise
            logger.warning("Request %s: dispatch failed: %r", req.id, exc)
        if details:
            break
    if not details:
        raise RunFailed("GitHub didn’t say which run it started. Look in the Actions tab there")
    run.workflow_run_id, run.url = details["workflow_run_id"], details["html_url"]
    try:
        await _add_event(session, req.id, "pass", f"Started a run in GitHub Actions · {run.url}")
    except (StaleDataError, IntegrityError):
        # The site was removed in this very moment, so nobody else knows about the run.
        await gh.cancel_run(details["workflow_run_id"])
        raise


def is_final(exc: Exception) -> bool:
    """Asking GitHub again will not help."""
    return (
        isinstance(exc, GitHubError)
        and exc.status is not None
        and exc.status < 500
        and not exc.is_rate_limit
    )


# The step of the workflow that is the agent's work: a part of its name on GitHub.
AGENT_STEP = {
    "claude": "claude-code-action",
    "openai": "codex-action",
    "gemini": "run-gemini-cli",
}


def _run_steps(run: AgentRun) -> tuple[tuple[str, str], ...]:
    """Steps that the chat tells about once they are done, with the event for each."""
    return (
        ("actions/checkout", "Repository checked out"),
        (AGENT_STEP[run.provider], f"{agent_name(run.provider)} finished working"),
    )


async def _report_steps(
    session: AsyncSession, gh: GitHubClient, req: Request, run: AgentRun, reported: set[str]
) -> None:
    """Tell how far a run has got. Only for show, so a failure here never fails the request."""
    steps = _run_steps(run)
    if len(reported) == len(steps):
        return
    try:
        jobs = await gh.list_run_jobs(run.workflow_run_id)
    except (GitHubError, AuthError, httpx.HTTPError) as exc:
        logger.info("Run %s: can't read its steps: %r", run.workflow_run_id, exc)
        return
    done = [
        step["name"] for job in jobs for step in job.get("steps") or []
        if step.get("conclusion") == "success"
    ]
    for part, text in steps:
        if text not in reported and any(part in name for name in done):
            reported.add(text)
            await _add_event_once(session, req.id, run.dispatched_at, text)


async def _finished_run(
    session: AsyncSession, gh: GitHubClient, req: Request, run: AgentRun
) -> dict:
    """Follow the run until GitHub says that it is over, and cancel it if the user wants that."""
    cancelled = False
    silent_since: datetime | None = None
    reported: set[str] = set()
    while True:
        await session.refresh(run, ["stop_requested_at"])
        await session.commit()
        stop = run.stop_requested_at
        data = None
        new = run.dispatched_at is not None and _now() - run.dispatched_at < NEW_RUN
        try:
            if stop and (not cancelled or _now() - stop > FORCE_CANCEL_AFTER):
                await cancel_run(gh, run.workflow_run_id, cancelled, new)
                cancelled = True
            data = await run_of(gh, run.workflow_run_id, new)
            silent_since = None
        except RETRYABLE as exc:
            silent_since = silent_since or _now()
            if is_final(exc) or _now() - silent_since > GITHUB_SILENCE:
                raise
            logger.warning("Run %s: poll failed: %r", run.workflow_run_id, exc)
        if data and data["status"] == "completed":
            if stop:
                raise Stopped
            return data
        started = data and data["status"] == "in_progress"
        if started and not stop and req.status == RequestStatus.queued:
            req.status = RequestStatus.working
            agent = agent_name(run.provider)
            await _add_event(session, req.id, agent.lower(), f"{agent} started working")
        if started and not stop:
            await _report_steps(session, gh, req, run, reported)
        await _pause()


async def _end_without_draft(
    session: AsyncSession, gh: GitHubClient, req: Request, run: AgentRun | None, exc: Exception
) -> None:
    """Record why there is nothing new. A draft from before this run stays up for review."""
    stopped = isinstance(exc, Stopped)
    await session.rollback()
    await session.refresh(req)
    if run is not None:
        await session.refresh(run)
    await session.commit()
    if req.draft_sha:
        # The run may have saved something before it ended. Nobody has seen that in a preview.
        before = req.draft_sha if run and run.updates_draft else run and run.base_sha
        try:
            if before and await gh.get_ref_sha(req.branch) != before:
                await gh.reset_branch(req.branch, before)
        except (GitHubError, AuthError, httpx.HTTPError) as error:
            logger.warning("Branch %s not put back: %r", req.branch, error)
        req.status = RequestStatus.review
    elif isinstance(exc, NothingChanged):
        req.status = RequestStatus.unchanged
    else:
        req.status = RequestStatus.stopped if stopped else RequestStatus.failed
    # _add_event commits, so the status and the event become visible together.
    if stopped:
        await _add_event(session, req.id, "pass", "Stopped", level="warn")
    elif isinstance(exc, NothingChanged):
        await _add_event(session, req.id, "pass", str(exc))
    else:
        await _add_event(session, req.id, "pass", error_text(exc), level="error")


async def run_request_job(request_id: uuid.UUID) -> None:
    """From a request, or a change to its draft, to a preview that can be approved."""
    async with SessionLocal() as session:
        loaded = await _load(session, request_id)
        if loaded is None:
            return
        req, site = loaded
        gh = client_for(site)
        run = None
        try:
            run = await session.scalar(
                select(AgentRun)
                .where(AgentRun.request_id == request_id)
                .order_by(AgentRun.created_at.desc())
                .limit(1)
            )
            if run is None:
                raise RunFailed("Pass was updated while working on this. Send it again")
            if run.workflow_run_id is None:
                await _start_run(session, gh, req, site)

            result = await _finished_run(session, gh, req, run)
            if result["conclusion"] != "success":
                auth = await key_of(session, site, run.provider)
                failure = await why_failed(gh, result, run, auth, _pause)
                if failure.key_problem:
                    await forget_key(
                        session, site, run.provider, failure.key_problem, run.dispatched_at
                    )
                raise failure

            commit_sha = await gh.get_ref_sha(req.branch)
            if commit_sha == run.base_sha:
                raise NothingChanged

            if req.status != RequestStatus.building:
                req.status = RequestStatus.building
                await _add_event(
                    session, request_id, "pass", f"Committed {commit_sha[:7]} to {req.branch}"
                )

            async def building(deployment: dict) -> None:
                # Who deploys: "vercel[bot]", or a person when a workflow does it.
                login = (deployment.get("creator") or {}).get("login") or ""
                by = f" · {login.removesuffix('[bot]')}" if login.endswith("[bot]") else ""
                await _add_event_once(
                    session, request_id, run.dispatched_at, f"Preview deployment started{by}"
                )

            url = await wait_for_preview(
                gh, req.branch, commit_sha, lambda: _check_stop(session, run), building
            )
            run.commit_sha = req.draft_sha = commit_sha
            req.preview_url = url
            req.status = RequestStatus.review
            await _add_event(session, request_id, "pass", "Preview ready")
        except Exception as exc:
            await session.rollback()
            if await session.scalar(select(Request.id).where(Request.id == request_id)) is None:
                logger.info("Request %s is gone: its site was removed", request_id)
                return
            if not isinstance(exc, (Stopped, RunFailed, NothingChanged)):
                logger.exception("Request %s failed", request_id)
            try:
                await _end_without_draft(session, gh, req, run, exc)
            except Exception:
                logger.exception("Failed to record error for %s", request_id)


# --- Shipping -----------------------------------------------------------------------------


class DraftConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__(
            "The draft conflicts with the site: the same place was changed in both. "
            "Update the draft first"
        )


def _pull_title(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= 72 else line[:71].rstrip() + "…"


async def _ensure_pull(gh: GitHubClient, req: Request, base: str) -> dict:
    """The request's pull request; a retried approval reuses the one it already opened."""
    if req.pr_number is not None:
        pull = await gh.get_pull(req.pr_number)
        if pull["merged"] or pull["state"] == "open":
            return pull
    pull = await gh.find_open_pull(head=req.branch, base=base)
    if pull is not None:
        return pull
    body = f"{req.text}\n\n{'Confirmed' if req.restore else 'Approved'} in Pass."
    if req.preview_url:
        body += f"\n\nPreview: {req.preview_url}"
    return await gh.create_pull(
        title=_pull_title(req.text), body=body, head=req.branch, base=base
    )


async def _merge_pull(gh: GitHubClient, number: int, req: Request, base: str) -> str:
    """Squash-merge the pull request unless it already is. Returns the commit on `base`.

    Only the commit that was in the preview is merged. draft_sha is empty for old drafts.
    """
    title, draft_sha = _pull_title(req.text), req.draft_sha
    for _ in range(MERGEABLE_POLLS):
        pull = await gh.get_pull(number)
        # GitHub works out `mergeable` in the background and returns null until it knows.
        if pull["merged"] or pull["mergeable"] is not None:
            break
        await _pause()
    if pull["merged"]:
        return pull["merge_commit_sha"]
    if pull["mergeable"] is False:
        raise SiteMoved if req.restore else DraftConflict
    head_sha = pull["head"]["sha"]
    if draft_sha and head_sha != draft_sha:
        raise RuntimeError(
            "The draft branch has commits that were not in the preview. "
            "Ask for a change to get a new preview"
        )
    if req.restore and await gh.get_ref_sha(base) != req.restore_base:
        raise SiteMoved
    try:
        return await gh.merge_pull(number, f"{title} (#{number})", head_sha)
    except RETRYABLE:
        # The merge may have gone through even though its response was lost.
        pull = await gh.get_pull(number)
        if pull["merged"]:
            return pull["merge_commit_sha"]
        raise


def error_text(exc: Exception) -> str:
    """Why a job failed, in words for the chat."""
    if isinstance(exc, GitHubLoginRequired):
        return "Pass can't use your GitHub account any more. Sign out, sign in again and retry"
    if isinstance(exc, AuthError):
        return f"Can't get a GitHub token ({exc})"
    if isinstance(exc, GitHubError):
        if exc.status == 403:
            return (
                "GitHub refused access. The GitHub App needs Actions, Contents and Pull requests: "
                f"read and write · {exc.reason or exc}"
            )
        return f"GitHub: {exc.reason or exc}"
    if isinstance(exc, httpx.HTTPError):
        return f"Can't reach GitHub ({type(exc).__name__})"
    if isinstance(exc, SQLAlchemyError):
        return "Pass couldn't save this. Try again in a few minutes"  # its own words are for our log
    return str(exc)


async def _make_restore(session: AsyncSession, gh: GitHubClient, req: Request, base: str) -> None:
    """The branch with the version's files, unless it was made before a restart."""
    if req.pr_number and (await gh.get_pull(req.pr_number))["merged"]:
        return  # and only the answer got lost
    if await gh.get_ref_sha(base) != req.restore_base:
        raise SiteMoved
    if req.draft_sha is None:
        branch = f"pass/restore-{req.id.hex[:12]}"
        commit = await make_commit(gh, req.text, req.restore_sha, req.restore_base)
        await gh.create_branch(branch, commit)
        req.branch, req.draft_sha = branch, await gh.get_ref_sha(branch)
        await session.commit()


async def _drop_restore(gh: GitHubClient, req: Request) -> None:
    """Merged by hand later, an abandoned restore would undo more than anybody confirmed."""
    if req.pr_number:
        try:
            await gh.close_pull(req.pr_number)
        except (*RETRYABLE, AuthError) as exc:
            logger.warning("Pull request %s in %s not closed: %r", req.pr_number, gh.repo, exc)


async def run_ship_job(request_id: uuid.UUID) -> None:
    """Ship an approved draft, or a restore. The request is already `deploying`.

    A failure before the merge puts it back to `review`, because nothing has changed on the site.
    A restore has nothing to review and becomes `failed`.
    After the merge it becomes `failed`; approving again then only re-checks the deployment.
    """
    async with SessionLocal() as session:
        loaded = await _load(session, request_id)
        if loaded is None:
            return
        req, site = loaded
        base = site.default_branch
        # An earlier approval, or this job before a restart, may have got that far.
        merged = req.merged
        await session.commit()

        gh = client_for(site)

        async def on_event(text: str, level: str = "info") -> None:
            await _add_event(session, request_id, "pass", text, level)

        try:
            if req.restore and not merged:
                await _make_restore(session, gh, req, base)
            pull = await _ensure_pull(gh, req, base)
            number = pull["number"]
            if req.pr_number != number:
                req.pr_number = number
                await on_event(f"Opened PR #{number} · {req.branch} → {base}")

            merge_sha = await _merge_pull(gh, number, req, base)
            req.merge_sha = merge_sha
            if not merged:
                merged = True
                req.merged_at = _now()
                await on_event(f"Merged PR #{number} into {base} · {merge_sha[:7]}")

            if req.restore:
                name = req.text.removeprefix("Back to ")
                await check_result(gh, req.draft_sha, merge_sha, name)

            await on_event("Waiting for the production deployment")
            url = await wait_for_production(gh, merge_sha)
            # on_event commits, so the status and the event become visible together.
            req.status = RequestStatus.live
            req.deploy_url = url[:1024]
            await on_event(f"Production is live · {url}")

        except Exception as exc:
            if not isinstance(exc, (DraftConflict, SiteMoved, Mismatch)):
                logger.exception("Shipping request %s failed", request_id)
            try:
                await session.rollback()
                await session.refresh(req)
                if req.restore and not merged:
                    await _drop_restore(gh, req)
                give_up = merged or req.restore
                req.status = RequestStatus.failed if give_up else RequestStatus.review
                await on_event(error_text(exc), level="error")
            except Exception:
                logger.exception("Failed to record error for %s", request_id)
