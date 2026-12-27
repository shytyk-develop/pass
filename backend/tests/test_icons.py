import asyncio
import base64

import httpx
import pytest

from app import icons
from app import web as app_web
from tests.conftest import log_in, repo
from tests.fake_web import PUBLIC, Body, FakeWeb
from tests.test_sites import connect, switch_user, two_people  # noqa: F401

pytestmark = pytest.mark.anyio

PNG = b"\x89PNG\r\n\x1a\n" + b"pixels"
ICO = b"\x00\x00\x01\x00" + b"pixels"
SVG = b'<?xml version="1.0"?>\n<!-- a mark -->\n<svg xmlns="http://www.w3.org/2000/svg"/>'


@pytest.fixture
def web(monkeypatch) -> FakeWeb:
    fake = FakeWeb()
    monkeypatch.setattr(app_web, "_addresses", fake.addresses)
    monkeypatch.setattr(
        icons, "_http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake))
    )
    monkeypatch.setattr(icons, "_kept", {})
    return fake


async def test_a_site_shows_its_own_icon(client, github, web):
    github.installations["octocat"] = {1: [repo(10, "octocat/shop")]}
    await log_in(client, github)
    site = (await connect(client, production_url="shop.example")).json()
    web.pages["https://shop.example/"] = '<link rel="icon" href="/mark.svg">'
    web.pages["https://shop.example/mark.svg"] = SVG

    for _ in range(2):
        response = await client.get(f"/sites/{site['id']}/icon")
        assert response.status_code == 200 and response.content == SVG
        assert response.headers["content-type"] == "image/svg+xml"
        assert "sandbox" in response.headers["content-security-policy"]
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "private, max-age=86400"
    assert len(web.opened) == 2  # the page and the icon, once


async def test_no_icon_is_an_empty_answer(client, github, web):
    github.installations["octocat"] = {1: [repo(10, "octocat/shop"), repo(11, "octocat/new")]}
    await log_in(client, github)
    down = (await connect(client, production_url="down.example")).json()
    for path in ("", "favicon.ico"):
        web.pages[f"https://down.example/{path}"] = httpx.ConnectError("no route")
    unnamed = (await connect(client, repo_id=11)).json()
    assert unnamed["production_url"] is None
    for site in (down, unnamed):
        response = await client.get(f"/sites/{site['id']}/icon")
        assert response.status_code == 204
        assert response.headers["cache-control"] == "private, max-age=600"


async def test_only_the_owner_gets_it(client, github, web, two_people):  # noqa: F811
    github.installations["octocat"] = {1: [repo(10, "octocat/shop")]}
    await log_in(client, github)
    site = (await connect(client, production_url="shop.example")).json()
    client.cookies.clear()
    assert (await client.get(f"/sites/{site['id']}/icon")).status_code == 401
    await switch_user(client, github, "anna", 77)
    assert (await client.get(f"/sites/{site['id']}/icon")).status_code == 404
    assert not web.opened


@pytest.mark.parametrize(
    ("head", "chosen"),
    [
        ('<link rel="shortcut icon" href="a.ico"><link rel="ICON" type="image/svg+xml" href="b">', "b"),
        ('<link rel=icon sizes=512x512 href=big><link rel=icon sizes=96x96 href=right>', "right"),
        ('<link rel=icon sizes=16x16 href=s><link rel=icon sizes="32x32" href=m>', "m"),
        ('<link rel="apple-touch-icon" sizes="180x180" href="t"><link rel="icon" href="i">', "i"),
        ('<link rel="apple-touch-icon" href="t"><link rel="mask-icon" href="m.svg">', "t"),
        (
            '<link rel=icon href=w media="(prefers-color-scheme: light)">'
            '<link rel=icon href=d media="(prefers-color-scheme: dark)">',
            "d",
        ),
        ('<link rel="stylesheet" href="icon.css"><link rel="icon">', None),
    ],
)
async def test_the_best_icon_comes_first(head, chosen):
    assert next(iter(icons.icon_links(f"<!doctype html><head>{head}</head>")), None) == chosen


async def test_where_an_icon_can_be(web):
    web.pages |= {
        # Only /favicon.ico, on a site that refuses the page itself
        "https://old.example/": httpx.Response(403),
        "https://old.example/favicon.ico": ICO,
        # After redirects, next to the final page and on another host
        "https://moved.example/": httpx.Response(308, headers={"Location": "//www.moved.example/en/"}),
        "https://www.moved.example/en/": '<link rel="icon" href="i.png?v=2">',
        "https://www.moved.example/en/i.png?v=2": httpx.Response(
            302, headers={"Location": "https://cdn.example/i.png"}
        ),
        "https://cdn.example/i.png": PNG,
        # The page sets the folder of its links
        "https://based.example/": '<base href="https://cdn.example/x/"><link rel="icon" href="../i.png">',
        # Inside the page
        "https://inline.example/": f'<link rel="icon" href="data:image/png;base64,{base64.b64encode(PNG).decode()}">',
        "https://emoji.example/": "<link rel=\"icon\" href=\"data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22><text>🎯</text></svg>\">",
        # The first one is gone, and a page answers in place of the second one
        "https://broken.example/": '<link rel=icon href=/1.svg><link rel=icon href=/2.png sizes=64x64><link rel=icon href=/3.png>',
        "https://broken.example/2.png": "<!doctype html><svg></svg>",
        "https://broken.example/3.png": PNG,
        # On its own port
        "http://port.example:8080/a": '<link rel="icon" href="/p.png">',
        "http://port.example:8080/p.png": PNG,
    }
    assert await icons.site_icon("https://old.example") == (ICO, "image/x-icon")
    assert await icons.site_icon("https://moved.example") == (PNG, "image/png")
    assert await icons.site_icon("https://based.example") == (PNG, "image/png")
    assert await icons.site_icon("https://inline.example") == (PNG, "image/png")
    assert (await icons.site_icon("https://emoji.example")).data.decode().endswith("🎯</text></svg>")
    assert await icons.site_icon("https://broken.example") == (PNG, "image/png")
    assert await icons.site_icon("http://port.example:8080/a") == (PNG, "image/png")


@pytest.mark.parametrize("encoding", ["none", "UTF-8", "binary", "identity"])
async def test_a_header_that_names_no_compression(web, encoding):
    headers = {"content-encoding": encoding}
    web.pages["https://odd.example/"] = httpx.Response(200, headers=headers, stream=Body(b"<link rel=icon href=/i.png>"))
    web.pages["https://odd.example/i.png"] = httpx.Response(200, headers=headers, stream=Body(PNG))
    assert await icons.site_icon("https://odd.example") == (PNG, "image/png")


async def test_a_page_that_cannot_be_unpacked(web):
    """Its final address is known all the same, and /favicon.ico is looked for there."""
    web.pages["https://br.example/"] = httpx.Response(302, headers={"location": "https://www.br.example/"})
    web.pages["https://www.br.example/"] = httpx.Response(200, headers={"content-encoding": "br"}, stream=Body(b"\x0b"))
    web.pages["https://www.br.example/favicon.ico"] = ICO
    assert await icons.site_icon("https://br.example") == (ICO, "image/x-icon")


async def test_a_page_that_python_does_not_understand(web):
    web.pages["https://bad.example/"] = '<link rel="icon" href="/i.png"><![x]>'
    web.pages["https://bad.example/i.png"] = PNG
    assert await icons.site_icon("https://bad.example") == (PNG, "image/png")


async def test_limits(web, monkeypatch):
    web.pages["https://big.example/favicon.ico"] = ICO + b"0" * icons.ICON_LIMIT
    web.pages["https://loop.example/"] = web.pages["https://loop.example/favicon.ico"] = (
        httpx.Response(302, headers={"Location": "/"})
    )
    web.pages["https://long.example/"] = '<link rel="icon" href="/i">' + "x" * icons.PAGE_LIMIT * 2
    web.pages["https://long.example/i"] = PNG
    assert await icons.site_icon("https://big.example") is None
    assert await icons.site_icon("https://loop.example") is None
    assert (await icons.site_icon("https://long.example")).data == PNG

    async def slow(host):
        await asyncio.sleep(5)

    monkeypatch.setattr(app_web, "_addresses", slow)
    monkeypatch.setattr(icons, "TIME_LIMIT", 0.05)
    assert await icons.site_icon("https://slow.example") is None

    monkeypatch.setattr(icons, "MAX_KEPT", 3)
    for n in range(9):
        await icons.site_icon(f"https://slow{n}.example")
    assert len(icons._kept) == 3


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254", "100.64.0.1",
        "0.0.0.0", "224.0.0.1", "::1", "fe80::1%en0", "fd00::1", "::ffff:10.0.0.1",
        "64:ff9b::a00:1", "2002:a00:1::", "ff0e::1",
    ],
)
async def test_nothing_inside_our_network_is_opened(web, address):
    web.dns["inside.example"] = [address]
    web.dns["both.example"] = [PUBLIC, address]
    assert await icons.site_icon("https://inside.example") is None
    assert await icons.site_icon("https://both.example") is None
    assert not web.opened

    # Neither after a redirect, nor for the icon alone
    web.pages["https://a.example/"] = httpx.Response(302, headers={"Location": "http://inside.example/"})
    web.pages["https://b.example/"] = '<link rel="icon" href="http://inside.example/i.png">'
    web.pages["https://c.example/"] = '<link rel="icon" href="file:///etc/passwd">'
    for name in "abc":
        assert await icons.site_icon(f"https://{name}.example") is None
    assert not any("inside" in address for address in web.opened)
    assert app_web.is_public(PUBLIC) and app_web.is_public("2606:4700::1111")
