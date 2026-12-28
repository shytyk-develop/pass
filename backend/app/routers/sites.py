import logging
import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app import jobs
from app.agent_setup import agent_status, confirm_key, enable_agent
from app.auth import AuthError, check_origin, current_user, get_github_token
from app.config import get_settings
from app.db import get_session
from app.geo import audits
from app.github import GitHubError, client_for, list_installation_repos, list_repos, read_blob
from app.icons import ICON_LIMIT, KEEP_FOUND, KEEP_MISSING, Icon, picture_type, site_icon
from app.models import STOPPABLE, AgentRun, GeoReport, Request, RequestStatus, Site, User
from app.providers import EFFORTS, PROVIDERS
from app.restore import plan_restore, start_restore
from app.schemas import (
    AgentOut,
    CatalogueOut,
    KeyConfirm,
    ReposOut,
    RequestOut,
    RestorePlan,
    RestoreStart,
    SiteCreate,
    SiteOut,
)
from app.sites import clean_url, load_request, own_site
from app.stacks import add_stacks

logger = logging.getLogger("pass.sites")

KEEP_BLOB = 30 * 24 * 3600

router = APIRouter(tags=["sites"], dependencies=[Depends(current_user), Depends(check_origin)])


@router.get("/github/repos", response_model=ReposOut)
async def get_repos(stacks: bool = False, user: User = Depends(current_user)) -> dict:
    """Repositories the user has given Pass access to on GitHub.

    `stacks` also reads what each one is built with. That can take seconds the first time; the list
    without it comes at once, with what is known already.
    """
    token = await get_github_token(user.id)
    repos = await list_repos(token)
    await add_stacks(token, repos, read=stacks)
    return {"repos": repos, "install_url": get_settings().github_install_url}


# Not "." or "..": these would lead to another address on GitHub.
Name = Annotated[str, Path(pattern=r"^[\w.-]*[\w-][\w.-]*$", max_length=100)]


@router.get("/github/repos/{owner}/{name}/icon/{sha}", response_class=Response)
async def get_repo_icon(
    owner: Name,
    name: Name,
    sha: Annotated[str, Path(pattern=r"^[0-9a-f]{40}$")],
    user: User = Depends(current_user),
) -> Response:
    """An icon from a repository, read with the user's own access. 204: there is none."""
    try:
        data = await read_blob(await get_github_token(user.id), f"{owner}/{name}", sha)
    except GitHubError as exc:
        if exc.status not in (403, 404, 409, 422):
            raise
        data = b""
    kind = picture_type(data) if len(data) <= ICON_LIMIT else None
    # The sha stands for exactly these bytes.
    return _picture(Icon(data, kind) if kind else None, KEEP_BLOB)


def _picture(icon: Icon | None, keep: int) -> Response:
    if icon is None:
        headers = {"Cache-Control": f"private, max-age={KEEP_MISSING}"}
        return Response(status_code=204, headers=headers)
    return Response(
        icon.data,
        media_type=icon.type,
        headers={
            "Cache-Control": f"private, max-age={keep}",
            # An SVG is a document. Opened on its own it must not run anything on our domain.
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/sites", response_model=list[SiteOut])
async def list_sites(
    user: User = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> list[Site]:
    rows = await session.scalars(
        select(Site).where(Site.user_id == user.id).order_by(Site.created_at, Site.id)
    )
    return list(rows)


@router.post("/sites", response_model=SiteOut, status_code=201)
async def connect_site(
    body: SiteCreate,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Site:
    """Connect a repository. Doing it again updates the site's address and its GitHub details."""
    production_url = clean_url(body.production_url)
    if (body.production_url or "").strip() and production_url is None:
        raise HTTPException(status_code=422, detail="The site's address is not a valid URL")

    # Everything about the repository comes from GitHub; the browser only says which one.
    try:
        repos = await list_installation_repos(
            await get_github_token(user.id), body.installation_id
        )
    except GitHubError as exc:
        if exc.status not in (403, 404):
            raise
        repos = []  # not an installation of this user
    repo = next((r for r in repos if r["id"] == body.repo_id), None)
    if repo is None:
        raise HTTPException(
            status_code=404, detail="Repository not found. Give Pass access to it on GitHub first"
        )
    if not repo["can_write"]:
        raise HTTPException(
            status_code=403, detail=f"You need write access to {repo['full_name']} on GitHub"
        )

    values = {
        "repo": repo["full_name"],
        "installation_id": repo["installation_id"],
        "default_branch": repo["default_branch"],
    }
    changes = dict(values)
    if body.production_url is not None:
        changes["production_url"] = production_url
    else:
        production_url = clean_url(repo["homepage"])
    site_id = await session.scalar(
        insert(Site)
        .values(
            id=uuid.uuid4(),
            user_id=user.id,
            github_repo_id=repo["id"],
            production_url=production_url,
            **values,
        )
        .on_conflict_do_update(index_elements=[Site.user_id, Site.github_repo_id], set_=changes)
        .returning(Site.id)
    )
    if "production_url" in changes:
        # Another address is another site: nobody would see what an audit of the old one finds, and it costs money.
        await session.execute(
            update(GeoReport)
            .where(
                GeoReport.site_id == site_id, GeoReport.kind.in_(("audit", "answers")), GeoReport.status == "running",
                GeoReport.stop_requested_at.is_(None), GeoReport.data["url"].astext.is_distinct_from(production_url),
            )
            .values(stop_requested_at=func.now())
            .execution_options(synchronize_session=False)
        )  # fmt: skip
    await session.commit()
    return await own_site(session, site_id, user)


@router.delete("/sites/{site_id}", status_code=204)
async def disconnect_site(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Delete the site with its requests, their events and runs. The repository stays as it is.

    Runs that are still busy are cancelled. 409 while a draft is being shipped.
    """
    site = await own_site(session, site_id, user)
    # Locked, so that nothing is added or approved while everything goes.
    await session.execute(select(Site.id).where(Site.id == site.id).with_for_update())
    requests = (
        await session.execute(
            select(Request.id, Request.status).where(Request.site_id == site.id).with_for_update()
        )
    ).all()
    if any(r.status == RequestStatus.deploying for r in requests):
        raise HTTPException(
            status_code=409,
            detail="A draft of this site is going live right now. Remove the site after that",
        )
    working = [r.id for r in requests if r.status in STOPPABLE]
    run_ids = list(
        await session.scalars(
            select(AgentRun.workflow_run_id)
            .where(AgentRun.request_id.in_(working), AgentRun.workflow_run_id.is_not(None))
            .ext(distinct_on(AgentRun.request_id))
            .order_by(AgentRun.request_id, AgentRun.created_at.desc())
        )
    )
    looking = await session.scalars(
        select(GeoReport.run_id).where(GeoReport.site_id == site.id, GeoReport.status == audits.RUNNING, GeoReport.run_id.is_not(None))
    )
    run_ids += looking
    gh = client_for(site)
    # The database deletes the events and runs along with their requests.
    await session.execute(delete(Request).where(Request.site_id == site.id))
    await session.execute(delete(Site).where(Site.id == site.id))
    await session.commit()

    for run_id in run_ids:
        try:
            await gh.cancel_run(run_id)
        except (GitHubError, AuthError, httpx.HTTPError) as exc:
            logger.warning("Run %s of a removed site not cancelled: %r", run_id, exc)
    return Response(status_code=204)


@router.get("/sites/{site_id}/icon", response_class=Response)
async def get_icon(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """The site's own icon. 204: it has none, has no address yet, or did not answer."""
    url = (await own_site(session, site_id, user)).production_url
    await session.close()  # the site may take seconds; the database connection is not needed
    return _picture(await site_icon(url) if url else None, KEEP_FOUND)


@router.get("/agents", response_model=CatalogueOut)
async def get_agents() -> dict:
    """Every provider, model and effort level that a request may ask for."""
    return {"providers": PROVIDERS, "efforts": EFFORTS}


@router.get("/sites/{site_id}/agent", response_model=AgentOut)
async def get_agent(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """What is set up in the site's repository, and which providers have a key there."""
    site = await own_site(session, site_id, user)
    return await agent_status(session, client_for(site), site)


@router.post("/sites/{site_id}/agent", response_model=AgentOut)
async def set_up_agent(
    site_id: uuid.UUID,
    replace: bool = False,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Add the workflow file to the repository, or try that again. Takes up to 20 seconds or so.

    `replace` also overwrites a file that the user has changed; without it nothing happens to that.
    """
    return await enable_agent(session, await own_site(session, site_id, user), replace)


@router.get("/sites/{site_id}/restore", response_model=RestorePlan)
async def get_restore(
    site_id: uuid.UUID,
    to: uuid.UUID | None = None,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """What going back to a version undoes. Without `to`: to the site as it was before Pass."""
    return await plan_restore(session, await own_site(session, site_id, user), to)


@router.post("/sites/{site_id}/restore", response_model=RequestOut, status_code=202)
async def restore(
    site_id: uuid.UUID,
    body: RestoreStart,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Request:
    """Go back to a version. Safe to repeat. Poll GET /requests/{id} for `live`.

    409 `moved`: the site is no longer what GET /sites/{id}/restore described. Ask again.
    """
    site = await own_site(session, site_id, user)
    request_id, new = await start_restore(session, site, body.to, body.head)
    if new:
        jobs.start(request_id)
    return await load_request(session, request_id, user)


@router.post("/sites/{site_id}/agent/confirm", response_model=AgentOut)
async def confirm_agent(
    site_id: uuid.UUID,
    body: KeyConfirm | None = None,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """“I've added it”. Takes no key: that goes into the repository's secrets, never to Pass."""
    body = body or KeyConfirm()
    site = await own_site(session, site_id, user)
    return await confirm_key(session, site, body.provider, body.auth)
