"""The versions of a site: every request that went live, numbered in the order they were merged."""
from __future__ import annotations

import asyncio
import uuid
from typing import Any
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.github import GitHubClient, GitHubError
from app.models import Request, RequestStatus, Site

_ORDER = (func.coalesce(Request.merged_at, Request.created_at), Request.id)


async def merged_requests(session: AsyncSession, site_id: uuid.UUID) -> list[Request]:
    """Everything of the site that is in the default branch, oldest first, live or not."""
    rows = await session.scalars(
        select(Request)
        .where(
            Request.site_id == site_id,
            Request.merged_at.is_not(None) | (Request.status == RequestStatus.live),
        )
        .order_by(*_ORDER)
    )
    return list(rows)


def number(merged: list[Request]) -> dict[uuid.UUID, int]:
    """The first one that went live is v1."""
    live = [r for r in merged if r.status == RequestStatus.live]
    return {r.id: i for i, r in enumerate(live, 1)}


def not_built(merged: list[Request]) -> list[Request]:
    """Merged after the version that visitors see, but the site did not come up with them."""
    last = max((i for i, r in enumerate(merged) if r.status == RequestStatus.live), default=-1)
    return [r for r in merged[last + 1 :] if r.status == RequestStatus.failed]


def still_in(merged: list[Request]) -> set[uuid.UUID]:
    """Of these, the ones whose changes the site has now: going back to a version has undone what came after it."""
    now: frozenset[uuid.UUID] = frozenset()
    at: dict[str, frozenset[uuid.UUID]] = {}
    for request in merged:
        now = at.get(request.restore_sha, frozenset()) if request.restore_sha else now | {request.id}
        if request.merge_sha:
            at[request.merge_sha] = now
    return set(now)


def _host(url: str | None) -> str:
    return (urlsplit(url or "").hostname or "").removeprefix("www.")


def view_url(site: Site, deploy_url: str | None) -> str | None:
    """Where to look at one version. Some hosts only tell the site's own address: not worth a link."""
    if not deploy_url or not site.production_url or _host(deploy_url) == _host(site.production_url):
        return None
    return deploy_url


async def find_commits(session: AsyncSession, gh: GitHubClient, merged: list[Request]) -> None:
    """Learn the merge commits of requests from before Pass kept them, from their pull requests."""
    unknown = [r for r in merged if not r.merge_sha and r.pr_number]

    async def ask(row: Request) -> str | None:
        try:
            pull = await gh.get_pull(row.pr_number)
        except GitHubError as exc:
            if exc.status == 404:
                return None
            raise
        return pull["merge_commit_sha"] if pull["merged"] else None

    for start in range(0, len(unknown), 10):
        some = unknown[start : start + 10]
        for row, sha in zip(some, await asyncio.gather(*map(ask, some))):
            row.merge_sha = sha
        await session.commit()


async def draft_state(gh: GitHubClient, site: Site, req: Request) -> dict[str, Any]:
    """Whether the site is still what the draft was made from. `head` is what it is now.

    Pass's own workflow file does not count: visitors do not see it.
    """
    head = await gh.get_ref_sha(site.default_branch)
    files = (await gh.compare(req.draft_sha or req.branch, head)).get("files") or []
    changed = any(not f["filename"].startswith(".github/workflows/") for f in files)
    conflict = False
    if changed and req.pr_number:  # opened by an approval that did not get through
        pull = await gh.get_pull(req.pr_number)
        conflict = pull["state"] == "open" and pull["mergeable"] is False
    return {"changed": changed, "conflict": conflict, "head": head}


async def lock_site(session: AsyncSession, site_id: uuid.UUID) -> None:
    """Until the commit, nothing else of this site is started or goes live."""
    await session.execute(select(Site.id).where(Site.id == site_id).with_for_update())


async def refuse_while_restoring(
    session: AsyncSession, site_id: uuid.UUID, but: uuid.UUID | None = None
) -> None:
    """Call it with the site locked. New work would start from files that are about to be replaced."""
    text = await session.scalar(
        select(Request.text).where(
            Request.site_id == site_id,
            Request.restore_sha.is_not(None),
            Request.status == RequestStatus.deploying,
            Request.id != (but or uuid.UUID(int=0)),
        )
    )
    if text:
        message = f"The site is going {text[:1].lower()}{text[1:]}. Try again when that is done"
        raise HTTPException(status_code=409, detail={"code": "restoring", "message": message})
