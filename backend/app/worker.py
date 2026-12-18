"""Background job: branch → Grok agent → commit → status updates."""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import select

from app.agent import run_grok_agent
from app.db import SessionLocal
from app.github import GitHubClient, GitHubError
from app.models import Event, Request, RequestStatus

logger = logging.getLogger("pass.worker")

PAGE_CANDIDATES = ("app/page.tsx", "src/app/page.tsx", "pages/index.tsx")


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

            for path, content in pending.items():
                _, sha = await gh.read_file(path, ref=branch)
                await gh.write_file(
                    path=path,
                    content=content,
                    branch=branch,
                    message=f"pass: {summary[:72]}",
                    sha=sha,
                )
                await on_event("pass", f"Committed {path}")

            await on_event("pass", f"Draft ready on {branch} · {summary}")
            # Stay on building until preview/deploy exists in a later step
            await session.commit()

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
