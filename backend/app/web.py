"""Opening addresses that come from people and from other sites.

It is this server that opens them. So it connects to public internet addresses only, also after a
redirect, and never reads or unpacks more than the caller has asked for.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
import zlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

import httpx

MAX_REDIRECTS = 5
MAX_ENCODINGS = 2  # one inside the other; more of them only make work
# A name server that never answers holds a thread for up to a minute. Not one of those that everything
# else in this process needs, such as asking for GitHub's address.
_lookups = ThreadPoolExecutor(8, thread_name_prefix="lookup")


class Refused(Exception):
    """This address must not be opened, or what it answers can't be read."""


class NotPublic(Refused):
    """It is not an address on the public internet."""


class OtherPort(Refused):
    """Not one of the ports that the caller allows."""


class Unreadable(Refused):
    """It has answered, but in a compression that Pass can't take apart."""

    def __init__(self, why: str, url: httpx.URL | None = None) -> None:
        super().__init__(why)
        self.url = url  # the final one


class Answer(NamedTuple):
    url: httpx.URL  # the final one
    status: int
    headers: httpx.Headers
    body: bytes
    cut: bool  # there was more


# What a failed fetch() raises.
FAILURES = (Refused, httpx.HTTPError, httpx.InvalidURL, OSError, ValueError)


async def _addresses(host: str) -> list[str]:
    found = await asyncio.get_running_loop().run_in_executor(
        _lookups, lambda: socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    )
    return [info[4][0] for info in found]


def is_public(address: str) -> bool:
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
    if not addresses or not all(map(is_public, addresses)):
        raise NotPublic(host)
    return next((a for a in addresses if ":" not in a), addresses[0])


PACKED = {"gzip", "x-gzip", "deflate"}
UNKNOWN = {"br", "zstd", "compress", "x-compress"}


def unpack(body: bytes, encoding: str, limit: int) -> tuple[bytes, bool]:
    """The body without its compression, at most `limit` bytes of it, and whether there was more.

    httpx would unpack all of it first: a few kilobytes can turn into gigabytes.
    """
    cut = False
    names = [name.strip() for name in encoding.lower().split(",")]
    # Some servers write “none” or “utf-8” here, for a body that is not compressed at all.
    names = [name for name in names if name in PACKED or name in UNKNOWN]
    if len(names) > MAX_ENCODINGS or UNKNOWN & set(names):
        raise Unreadable(f"Content-Encoding: {encoding[:40]}")
    for name in reversed(names):
        try:
            body, more = _inflate(body, zlib.MAX_WBITS | 32, limit)  # gzip or zlib, as it says itself
        except zlib.error:
            if name != "deflate":
                raise Unreadable("broken compression") from None
            try:
                body, more = _inflate(body, -zlib.MAX_WBITS, limit)  # some send it without a header
            except zlib.error:
                raise Unreadable("broken compression") from None
        cut = cut or more
    return body, cut


def _inflate(body: bytes, bits: int, limit: int) -> tuple[bytes, bool]:
    data = zlib.decompressobj(bits).decompress(body, limit + 1)
    return data[:limit], len(data) > limit


async def fetch(
    client: httpx.AsyncClient,
    url: httpx.URL,
    limit: int,
    *,
    ports: frozenset[int] | None = None,
    check: Callable[[httpx.URL], None] | None = None,
) -> Answer:
    """What the address answers after its redirects. Raises one of FAILURES.

    Another status than 200 is an answer too, without its body.

    `check` sees every address before it is opened, and raises to stop there. `client` must not use
    the proxies of the environment: _public_ip decides where a connection goes. It has a limit for
    each step only, so the caller sets one for everything together.
    """
    for _ in range(MAX_REDIRECTS + 1):
        if url.scheme not in ("http", "https") or not url.host:
            raise Refused(url.scheme)
        port = {"http": 80, "https": 443}[url.scheme] if url.port is None else url.port
        if ports is not None and port not in ports:
            raise OtherPort(str(port))
        if check:
            check(url)
        host = url.raw_host.decode("ascii")
        request = client.build_request(
            "GET",
            url.copy_with(host=await _public_ip(host), userinfo=b""),
            headers={"Host": url.netloc.decode("ascii")},
            extensions={"sni_hostname": host},  # the certificate is checked against the name
        )
        response = await client.send(request, stream=True, follow_redirects=False)
        try:
            if response.has_redirect_location:
                url = url.join(response.headers["location"])
                continue
            if response.status_code != 200:
                return Answer(url, response.status_code, response.headers, b"", False)
            body = bytearray()
            async for chunk in response.aiter_raw():
                body += chunk
                if len(body) > limit:
                    break
            encoding = response.headers.get("content-encoding", "")
            try:
                data, more = unpack(bytes(body[:limit]), encoding, limit)
            except Unreadable as exc:
                raise Unreadable(str(exc), url) from None
            return Answer(url, response.status_code, response.headers, data, more or len(body) > limit)
        finally:
            await response.aclose()
    raise Refused("too many redirects")
