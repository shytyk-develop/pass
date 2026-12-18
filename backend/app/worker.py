"""Background job: branch → Grok agent → commit → preview → status updates."""
from __future__ import annotations

import asyncio
import logging
import uuid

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


async def wait_for_preview(gh: GitHubClient, branch: str, commit_sha: str) -> str:
    """Poll GitHub until the commit's deployment succeeds. Returns the preview URL."""
    last_error: Exception | None = None
    try:
        async with asyncio.timeout(PREVIEW_TIMEOUT):
            while True:
                try:
                    deployment = await _find_deployment(gh, branch, commit_sha)
                    statuses = (
                        await gh.list_deployment_statuses(deployment["id"]) if deployment else []
                    )
                    last_error = None
                except (GitHubError, httpx.HTTPError) as exc:
                    # One failed poll should not fail the request; report it if it persists.
                    logger.warning("Preview poll for %s failed: %r", branch, exc)
                    last_error = exc
                    statuses = []

                if statuses:
                    latest = statuses[0]
                    url = latest.get("environment_url") or latest.get("target_url")
                    if latest["state"] == "success" and url:
                        return url
                    if latest["state"] in ("failure", "error"):
                        reason = latest.get("description") or latest["state"]
                        raise RuntimeError(f"Preview deployment failed: {reason}")

                await asyncio.sleep(PREVIEW_POLL_INTERVAL)
    except TimeoutError:
        detail = f" · last error: {last_error!r}" if last_error else ""
        raise RuntimeError(
            f"Preview was not ready after {PREVIEW_TIMEOUT:.0f}s{detail}"
        ) from last_error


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
