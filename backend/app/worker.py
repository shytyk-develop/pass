"""Background jobs.

run_request_job: branch → Grok agent → commit → preview → review.
run_ship_job: pull request → squash merge into main → production deployment → live.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable

import httpx
from sqlalchemy import select

from app.agent import run_grok_agent
from app.db import SessionLocal
from app.github import GitHubClient, GitHubError
from app.models import Event, Request, RequestStatus

logger = logging.getLogger("pass.worker")

PAGE_CANDIDATES = ("app/page.tsx", "src/app/page.tsx", "pages/index.tsx")

PREVIEW_POLL_INTERVAL = 3.0  # seconds
PREVIEW_TIMEOUT = 180.0  # seconds

BASE_BRANCH = "main"
PRODUCTION_TIMEOUT = 300.0  # seconds
MERGEABLE_POLL_INTERVAL = 1.0  # seconds
MERGEABLE_POLLS = 20


async def _add_event(
    session,
    request_id: uuid.UUID,
    source: str,
    text: str,
    level: str = "info",
) -> None:
    session.add(Event(request_id=request_id, source=source, text=text, level=level))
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
    by "main" finds nothing. A preview of the same commit must not count as live. The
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
) -> str:
    """Poll GitHub until the deployment `find` returns succeeds. Returns its URL."""
    last_error: Exception | None = None
    try:
        async with asyncio.timeout(timeout):
            while True:
                try:
                    deployment = await find()
                    statuses = (
                        await gh.list_deployment_statuses(deployment["id"]) if deployment else []
                    )
                    last_error = None
                except (GitHubError, httpx.HTTPError) as exc:
                    # One failed poll should not fail the request; report it if it persists.
                    logger.warning("%s poll failed: %r", label, exc)
                    last_error = exc
                    statuses = []

                if statuses:
                    latest = statuses[0]
                    url = latest.get("environment_url") or latest.get("target_url")
                    if latest["state"] == "success" and url:
                        return url
                    if latest["state"] in ("failure", "error"):
                        reason = latest.get("description") or latest["state"]
                        raise RuntimeError(f"{label} deployment failed: {reason}")

                await asyncio.sleep(PREVIEW_POLL_INTERVAL)
    except TimeoutError:
        detail = f" · last error: {last_error!r}" if last_error else ""
        raise RuntimeError(
            f"{label} was not ready after {timeout:.0f}s{detail}"
        ) from last_error


async def wait_for_preview(gh: GitHubClient, branch: str, commit_sha: str) -> str:
    """Wait for the draft commit's deployment. Returns the preview URL."""
    return await _wait_for_deployment(
        gh, lambda: _find_deployment(gh, branch, commit_sha), "Preview", PREVIEW_TIMEOUT
    )


async def wait_for_production(gh: GitHubClient, commit_sha: str) -> str:
    """Wait for the merge commit's production deployment. Returns its URL."""
    return await _wait_for_deployment(
        gh, lambda: _find_production_deployment(gh, commit_sha), "Production", PRODUCTION_TIMEOUT
    )


async def run_request_job(request_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        result = await session.execute(select(Request).where(Request.id == request_id))
        req = result.scalar_one_or_none()
        if req is None:
            logger.error("Request %s not found", request_id)
            return

        short = str(request_id).replace("-", "")[:12]
        branch = f"pass/req-{short}"

        async def on_event(source: str, text: str, level: str = "info") -> None:
            await _add_event(session, request_id, source, text, level)

        try:
            await on_event("pass", f"New request · “{req.text}”")
            await _set_status(session, req, RequestStatus.thinking)

            gh = GitHubClient()
            main_sha = await gh.get_ref_sha("main")
            await on_event("pass", f"Creating branch {branch} from main")
            await gh.create_branch(branch, main_sha)
            req.branch = branch
            await session.commit()

            paths = await gh.list_file_paths("main")
            page_path = next((p for p in PAGE_CANDIDATES if p in paths), None)
            if page_path is None:
                # fall back to first *page.tsx*
                page_path = next((p for p in paths if p.endswith("page.tsx")), "app/page.tsx")
            page_content, _ = await gh.read_file(page_path, ref=branch)
            await on_event("pass", f"Loaded repo tree · {len(paths)} files · focus {page_path}")

            await _set_status(session, req, RequestStatus.working)
            await on_event("pass", "Starting agent-1")

            pending, summary = await run_grok_agent(
                user_request=req.text,
                branch=branch,
                gh=gh,
                file_paths=paths,
                page_tsx=page_content or "(missing)",
                page_tsx_path=page_path,
                on_event=on_event,
            )

            await _set_status(session, req, RequestStatus.building)
            await on_event("pass", f"Committing {len(pending)} file(s) to {branch}")

            commit_sha: str | None = None
            for path, content in pending.items():
                _, sha = await gh.read_file(path, ref=branch)
                written = await gh.write_file(
                    path=path,
                    content=content,
                    branch=branch,
                    message=f"pass: {summary[:72]}",
                    sha=sha,
                )
                commit_sha = written["commit"]["sha"]
                await on_event("pass", f"Committed {path}")

            await on_event("pass", f"Draft ready on {branch} · {summary}")

            if commit_sha is None:
                # Nothing was committed, so there is no deployment to wait for.
                req.status = RequestStatus.review
                await on_event("pass", "No changes to preview")
                return

            url = await wait_for_preview(gh, branch, commit_sha)
            # on_event commits, so the URL, status and event become visible together.
            req.preview_url = url
            req.status = RequestStatus.review
            await on_event("pass", "Preview ready")

        except Exception as exc:
            logger.exception("Request %s failed", request_id)
            try:
                await session.rollback()
                result = await session.execute(select(Request).where(Request.id == request_id))
                req = result.scalar_one_or_none()
                if req is not None:
                    req.status = RequestStatus.failed
                    await session.commit()
                msg = str(exc)
                if isinstance(exc, GitHubError):
                    msg = f"GitHub error: {exc}"
                await _add_event(session, request_id, "pass", msg, level="error")
            except Exception:
                logger.exception("Failed to record error for %s", request_id)


def _pull_title(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= 72 else line[:71].rstrip() + "…"


async def _ensure_pull(gh: GitHubClient, req: Request) -> dict:
    """The request's pull request; a retried approval reuses the one it already opened."""
    if req.pr_number is not None:
        pull = await gh.get_pull(req.pr_number)
        if pull["merged"] or pull["state"] == "open":
            return pull
    pull = await gh.find_open_pull(head=req.branch, base=BASE_BRANCH)
    if pull is not None:
        return pull
    body = f"{req.text}\n\nApproved in Pass."
    if req.preview_url:
        body += f"\n\nPreview: {req.preview_url}"
    return await gh.create_pull(
        title=_pull_title(req.text), body=body, head=req.branch, base=BASE_BRANCH
    )


async def _merge_pull(gh: GitHubClient, number: int, title: str) -> str:
    """Squash-merge the pull request unless it already is. Returns the commit on main."""
    for _ in range(MERGEABLE_POLLS):
        pull = await gh.get_pull(number)
        # GitHub works out `mergeable` in the background and returns null until it knows.
        if pull["merged"] or pull["mergeable"] is not None:
            break
        await asyncio.sleep(MERGEABLE_POLL_INTERVAL)
    if pull["merged"]:
        return pull["merge_commit_sha"]
    if pull["mergeable"] is False:
        raise RuntimeError(f"PR #{number} conflicts with {BASE_BRANCH}")
    try:
        return await gh.squash_pull(number, f"{title} (#{number})", pull["head"]["sha"])
    except (GitHubError, httpx.HTTPError):
        # The merge may have gone through even though its response was lost.
        pull = await gh.get_pull(number)
        if pull["merged"]:
            return pull["merge_commit_sha"]
        raise


def _ship_error(exc: Exception) -> str:
    if isinstance(exc, GitHubError):
        if exc.status == 403:
            return (
                "GitHub refused access. The token needs Contents and Pull requests: "
                f"read and write · {exc.reason or exc}"
            )
        return f"GitHub: {exc.reason or exc}"
    if isinstance(exc, httpx.HTTPError):
        return f"Can't reach GitHub ({type(exc).__name__})"
    return str(exc)


async def run_ship_job(request_id: uuid.UUID, merged: bool = False) -> None:
    """Ship an approved draft. The request is already `deploying`.

    A failure before the merge puts it back to `review`, because nothing has changed on main.
    After the merge it becomes `failed`; approving again then only re-checks the deployment,
    and `merged` says that an earlier approval got that far.
    """
    async with SessionLocal() as session:
        req = await session.get(Request, request_id)
        if req is None:
            logger.error("Request %s not found", request_id)
            return

        async def on_event(text: str, level: str = "info") -> None:
            await _add_event(session, request_id, "pass", text, level)

        try:
            gh = GitHubClient()
            pull = await _ensure_pull(gh, req)
            number = pull["number"]
            if req.pr_number != number:
                req.pr_number = number
                await on_event(f"Opened PR #{number} · {req.branch} → {BASE_BRANCH}")

            merge_sha = await _merge_pull(gh, number, _pull_title(req.text))
            merged = True
            await on_event(f"Merged PR #{number} into {BASE_BRANCH} · {merge_sha[:7]}")

            await on_event("Waiting for the production deployment")
            url = await wait_for_production(gh, merge_sha)
            # on_event commits, so the status and the event become visible together.
            req.status = RequestStatus.live
            await on_event(f"Production is live · {url}")

        except Exception as exc:
            logger.exception("Shipping request %s failed", request_id)
            try:
                await session.rollback()
                await session.refresh(req)
                req.status = RequestStatus.failed if merged else RequestStatus.review
                await on_event(_ship_error(exc), level="error")
            except Exception:
                logger.exception("Failed to record error for %s", request_id)
