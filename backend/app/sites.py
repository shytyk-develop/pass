"""Sites: the GitHub repositories a user has connected to Pass."""
import uuid
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Site, User


async def own_site(session: AsyncSession, site_id: uuid.UUID, user: User) -> Site:
    """The user's own site. Someone else's is a 404 too, so nobody learns that it exists."""
    site = await session.scalar(select(Site).where(Site.id == site_id, Site.user_id == user.id))
    if site is None:
        raise HTTPException(status_code=404, detail="Site not found")
    return site


def clean_url(value: str | None) -> str | None:
    """An http(s) address, or None. People and GitHub often leave out the https://."""
    url = (value or "").strip()
    if not url:
        return None
    if "://" not in url:
        url = f"https://{url}"
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host or any(c.isspace() for c in url):
        return None
    # `javascript:alert(1)` turns into a host with a strange port and stops here.
    if "." not in host and host != "localhost":
        return None
    return url
