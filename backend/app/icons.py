"""The icon of a site: the one that browsers and search engines show for it.

The address comes from a user, and it is this server that opens it. So it connects to public
internet addresses only, also after a redirect, and tells a picture by its bytes, not by what the
site calls it.
"""
import asyncio
import base64
import ipaddress
import logging
import re
import socket
import time
from html.parser import HTMLParser
from typing import NamedTuple
from urllib.parse import unquote_to_bytes

import httpx

logger = logging.getLogger("pass.icons")

PAGE_LIMIT = 512 * 1024  # icons are named in the page's head
ICON_LIMIT = 256 * 1024
MAX_REDIRECTS = 5
MAX_TRIES = 4  # icons of one page to try before /favicon.ico
TIME_LIMIT = 10.0  # for everything together
KEEP_FOUND = 24 * 3600
KEEP_MISSING = 600
MAX_KEPT = 100

SVG = re.compile(
    rb"\A(?:\xef\xbb\xbf)?\s*(?:<\?xml[^>]*>\s*)?(?:<!--.*?-->\s*|<!DOCTYPE\s+svg[^>]*>\s*)*<svg[\s>]",
    re.IGNORECASE | re.DOTALL,
)


class Icon(NamedTuple):
    data: bytes
    type: str


class NoIcon(Exception):
    """This address gives no icon, or must not be opened."""


FAILURES = (NoIcon, httpx.HTTPError, httpx.InvalidURL, OSError, ValueError)

# In memory only: address → (when to look again, what was found).
_kept: dict[str, tuple[float, Icon | None]] = {}


async def site_icon(url: str) -> Icon | None:
    """The icon of the site at `url`, or None. Never raises because of the site."""
    until, icon = _kept.get(url, (0.0, None))
    if until > time.monotonic():
        return icon
    try:
        icon = await asyncio.wait_for(_find(url), TIME_LIMIT)
    except (*FAILURES, asyncio.TimeoutError) as exc:
        logger.info("No icon: %s", type(exc).__name__)
        icon = None
    _kept.pop(url, None)
    while len(_kept) >= MAX_KEPT:
        _kept.pop(next(iter(_kept)))  # the oldest
    _kept[url] = (time.monotonic() + (KEEP_FOUND if icon else KEEP_MISSING), icon)
    return icon


async def _find(url: str) -> Icon | None:
    page = httpx.URL(url)
    links: list[str] = []
    async with _http() as client:
        try:
            page, html = await _read(client, page, PAGE_LIMIT, cut=True)
            # In a thread: a huge or broken page must not hold up everyone else.
            links = await asyncio.to_thread(icon_links, html.decode("utf-8", "replace"))
        except FAILURES:
            pass  # a site that refuses the page may still give its /favicon.ico
        for link in [*links[:MAX_TRIES], "/favicon.ico"]:
            try:
                if link.startswith("data:"):
                    data = _inline(link)
                else:
                    _, data = await _read(client, page.join(link), ICON_LIMIT)
            except FAILURES:
                continue
            if kind := picture_type(data):
                return Icon(data, kind)
    return None


# --- Opening an address -------------------------------------------------------------------


def _http() -> httpx.AsyncClient:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; favicon)",
        "Accept-Encoding": "identity",
        # Some sites have one icon for dark screens and one for light ones.
        "Sec-CH-Prefers-Color-Scheme": "dark",
    }
    # Without the proxy settings of the environment: _public_ip decides where a connection goes.
    return httpx.AsyncClient(timeout=6.0, headers=headers, trust_env=False)


async def _addresses(host: str) -> list[str]:
    found = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return [info[4][0] for info in found]


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour or ip.teredo or ip not in ipaddress.ip_network("2000::/3"):
            return False  # these may lead to an IPv4 address inside
    return ip.is_global and not ip.is_multicast


async def _public_ip(host: str) -> str:
    """Where to connect. The caller uses exactly this address, so DNS can't change its mind."""
    addresses = await _addresses(host)
    if not addresses or not all(map(_is_public, addresses)):
        raise NoIcon(host)
    return next((a for a in addresses if ":" not in a), addresses[0])


async def _read(
    client: httpx.AsyncClient, url: httpx.URL, limit: int, *, cut: bool = False
) -> tuple[httpx.URL, bytes]:
    """The final address and what it answers. More than `limit` is an error, or left out (`cut`)."""
    for _ in range(MAX_REDIRECTS + 1):
        if url.scheme not in ("http", "https") or not url.host:
            raise NoIcon(url.scheme)
        host = url.raw_host.decode("ascii")
        request = client.build_request(
            "GET",
            url.copy_with(host=await _public_ip(host), userinfo=b""),
            headers={"Host": url.netloc.decode("ascii")},
            extensions={"sni_hostname": host},  # the certificate is checked against the name
        )
        response = await client.send(request, stream=True)
        try:
            if response.has_redirect_location:
                url = url.join(response.headers["location"])
                continue
            if response.status_code != 200:
                raise NoIcon(f"HTTP {response.status_code}")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > limit:
                    if not cut:
                        raise NoIcon("too big")
                    break
            return url, bytes(body[:limit])
        finally:
            await response.aclose()
    raise NoIcon("too many redirects")


def _inline(link: str) -> bytes:
    """What a data: address holds."""
    head, _, body = link.partition(",")
    data = unquote_to_bytes(body)
    if len(data) > ICON_LIMIT:
        raise NoIcon("too big")
    return base64.b64decode(data) if head.lower().endswith(";base64") else data


# --- Reading the page and the picture -----------------------------------------------------


class _Head(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.base = ""
        self.icons: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {name: (value or "").strip() for name, value in attrs}
        if tag == "base":
            self.base = self.base or a.get("href", "")
        elif tag == "link" and a.get("href"):
            rel = a.get("rel", "").lower().split()
            if "icon" in rel or any(r.startswith("apple-touch-icon") for r in rel):
                self.icons.append({**a, "touch": "" if "icon" in rel else "yes"})


def _rank(link: dict[str, str]) -> tuple:
    """Smaller is better: the icon of the browser's tab, for dark screens, sharp but not huge."""
    media = link.get("media", "").lower()
    sizes = [int(n) for n in re.findall(r"(\d{1,4})x\d", link.get("sizes", "").lower())]
    size = max(sizes, default=0)
    path = link["href"].split("?")[0].lower()
    if "svg" in link.get("type", "").lower() or path.endswith(".svg") or "image/svg" in path[:20]:
        grade = 0
    else:
        grade = 1 if size >= 48 else 3 if size else 2
    return (link["touch"], "light" in media, "dark" not in media, grade, size if grade == 1 else -size)


def icon_links(html: str) -> list[str]:
    """Addresses of the page's icons, the best one first."""
    head = _Head()
    head.feed(html)
    links = [link["href"] for link in sorted(head.icons, key=_rank)]
    if not head.base:
        return links
    base = httpx.URL(head.base)
    return [link if link.startswith("data:") else str(base.join(link)) for link in links]


def picture_type(data: bytes) -> str | None:
    """The type of a picture that browsers show, or None for anything else."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\x00\x00\x01\x00"):
        return "image/x-icon"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:12] == b"ftypavif":
        return "image/avif"
    return "image/svg+xml" if SVG.match(data[:4096]) else None
