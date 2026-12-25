import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app import jobs
from app.auth import check_origin, current_user
from app.db import get_session
from app.geo import reports
from app.models import User
from app.schemas import GeoOut
from app.sites import own_site

router = APIRouter(
    prefix="/sites/{site_id}/geo",
    tags=["geo"],
    dependencies=[Depends(current_user), Depends(check_origin)],
)


@router.get("", response_model=GeoOut)
async def get_geo(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """The last check of the live site, and what became of its findings. Poll it while `running`."""
    site = await own_site(session, site_id, user)
    # Usually app/jobs.py has done this already. It has not if the server was restarted just then.
    if report_id := await reports.start_again(session, site.id):
        jobs.check_site(report_id, again=True)
    return await reports.look(session, site)


@router.post("/check", response_model=GeoOut, status_code=202)
async def check_geo(
    site_id: uuid.UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Check the live site. Returns at once with `running`; one that is going on already is not repeated.

    409 `no_address`: Pass does not know where the site is. 429 `too_soon`: once a minute is enough.
    """
    site = await own_site(session, site_id, user)
    if report_id := await reports.start(session, site):
        jobs.check_site(report_id)
    return await reports.look(session, site)
