"""Reads a live site for app/geo/checks.py: its home page, robots.txt, sitemap and up to ten pages.

For an audit (app/geo/audit.py) it also takes the text of up to ten pages in the language of the customers. Those may
be others than the ones that are checked: which pages are checked stays the same, with an audit and without.

Plain requests, without JavaScript, a browser or a model. The address comes from a person, and nobody
has checked that the site is theirs, so everything here has a limit, and app/web.py decides what may be
opened at all.
"""
from __future__ import annotations

import asyncio
import re
import socket
import uuid
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit
from weakref import WeakValueDictionary

import httpx

from app import web
from app.config import get_settings
from app.geo.addresses import LEGAL, same_language
from app.geo.addresses import read as read_address
from app.geo.checks import (
    SMALL_SITE,
    Result,
    Site,
    Sitemap,
    closed_door,
    left_over,
    not_opened,
    owner_decides,
    refused,
    run_checks,
)
from app.geo.pages import LINES_LIMIT, MAX_ADDRESS, MAX_METAS, META_LIMIT, Page, PageText, decode, read_page, unescape
from app.geo.progress import Opened
from app.geo.robots import LIMIT as ROBOTS_LIMIT
from app.geo.robots import Robots, comparable

PORTS = frozenset({80, 443})
PAGE_LIMIT = 2 * 1024 * 1024
PAGE_TIME = 10.0  # for one address with its redirects
SITEMAP_TIME = 20.0  # for all sitemaps together
PAGES_TIME = 60.0  # for all pages but the home page
PAGES = 10
MORE = 150  # at most: those that an audit reads besides, to know what the site says in all
LINKS = 3  # of them, at least, for links of the home page that the sitemap doesn't have
AT_ONCE = 3  # requests to one site
CHILD_SITEMAPS = 3
SITEMAP_ADDRESSES = 5000

# So many sites are read at the same time by this server.
_free = asyncio.Semaphore(3)
# And only one of the same person: slow sites of one must not keep everybody else waiting.
_by_owner: WeakValueDictionary[uuid.UUID | None, asyncio.Lock] = WeakValueDictionary()

LOC = re.compile(r"<(?:\w{1,20}:)?loc>([^<]{1,3000})<", re.I)
CDATA = re.compile(r"<!\[CDATA\[|\]\]>")
CANONICAL = re.compile(r'<([^<>]{1,2000})>\s{0,5};\s{0,5}rel\s{0,5}=\s{0,5}"?canonical\b', re.I)
NO_PAGE = re.compile(
    r"\.(?:pdf|jpe?g|png|gif|webp|avif|svg|ico|mp[34]|webm|zip|gz|xml|json|txt|md|csv|js|css|woff2?|docx?|xlsx?|ics|rss|atom)$"
    r"|^/(?:api|_next|cdn-cgi|wp-admin|wp-json)(?:/|$)",
    re.I,
)
LOGIN = re.compile(r"^/(?:[a-z]{2}/)?(?:log-?in|sign-?in|auth|sso)(?:/|$)", re.I)


# Linux has a second error for a name that exists without an address.
UNKNOWN_NAME = {socket.EAI_NONAME, getattr(socket, "EAI_NODATA", socket.EAI_NONAME)}


class LeadsAway(Exception):
    """The address goes on to another site."""

    def __init__(self, host: str) -> None:
        super().__init__(host)
        self.host = host


FAILURES = (*web.FAILURES, LeadsAway, asyncio.TimeoutError)


@dataclass
class Scan:
    results: list[Result]
    address: str  # of the home page, after its redirects
    pages: int = 0  # how many could be read
    bots: list[dict[str, Any]] = field(default_factory=list)
    language: str = ""  # what the home page says about itself, such as “nl” or “nl-BE”
    texts: list[PageText] = field(default_factory=list)  # only for an audit
    all_texts: list[PageText] = field(default_factory=list)  # of every page that was read, in all languages
    whole: bool = False  # and those are all pages that Pass knows of


def _http() -> httpx.AsyncClient:
    where = get_settings().public_url
    about = f"; +{where}" if where.startswith("https://") else ""
    headers = {
        "User-Agent": f"Mozilla/5.0 (compatible; PassBot/1.0{about})",
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
        "Accept-Encoding": "identity",
        "Cache-Control": "no-cache",  # right after a change went live, above all
    }
    # Without the proxy settings of the environment: app/web.py decides where a connection goes.
    return httpx.AsyncClient(timeout=PAGE_TIME, headers=headers, trust_env=False)


def _host(url: httpx.URL) -> str:
    return url.host.lower().rstrip(".").removeprefix("www.")


class Reader:
    """Opens addresses of one site and no other."""

    def __init__(
        self, client: httpx.AsyncClient, start: httpx.URL, texts: bool = False, opened: Opened | None = None
    ) -> None:
        self.client = client
        self.host = _host(start)
        self.texts = texts  # keep what the pages say
        self.opened = opened or Opened()  # what has been read, for whoever waits

    def _check(self, url: httpx.URL) -> None:
        if _host(url) != self.host:
            raise LeadsAway(url.host)
        if len(str(url)) > MAX_ADDRESS:
            raise web.Refused("too long")

    async def open(self, url: httpx.URL, limit: int = PAGE_LIMIT) -> web.Answer:
        async with asyncio.timeout(PAGE_TIME):
            return await web.fetch(self.client, url, limit, ports=PORTS, check=self._check)

    def own(self, address: str) -> httpx.URL | None:
        try:
            url = httpx.URL(address).copy_with(fragment=None)
        except (httpx.InvalidURL, ValueError):
            return None
        ours = url.scheme in ("http", "https") and _host(url) == self.host and len(str(url)) <= MAX_ADDRESS
        return url if ours else None


def _reason(exc: Exception) -> str:
    if isinstance(exc, TimeoutError | httpx.TimeoutException):
        return "It didn’t answer in time"
    if isinstance(exc, LeadsAway):
        return f"It leads to another site, {exc.host[:100]}"
    if isinstance(exc, web.OtherPort):
        return "Pass opens only the usual ports, 80 and 443"
    return "Pass couldn’t open it"


def _certificate(exc: BaseException | None) -> bool:
    while exc is not None:
        if "CERTIFICATE_VERIFY_FAILED" in str(exc):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def _why_not(url: str, exc: Exception) -> Result:
    """The home page could not be opened. Only what is surely the site's own doing is a failure."""
    if isinstance(exc, LeadsAway):
        return closed_door(
            url, "The address leads to another site", "Pass checks only the address that it knows, and that one goes elsewhere.",
            f"If {exc.host[:100]} is your site, change the site’s address in Pass. If it is a login page, make the site public in "
            "the settings of your hosting.", f"goes on to {exc.host}",
        )  # fmt: skip
    if isinstance(exc, web.NotPublic) or (isinstance(exc, socket.gaierror) and exc.errno in UNKNOWN_NAME):
        # The same words for both: which names exist in the network of this server is nobody's business.
        return closed_door(
            url, "There is no public site at this address",
            "The internet doesn’t know the domain, or it leads to a private address. Nobody outside can open it.",
            "Check the site’s address in Pass, and the domain’s DNS settings.",
        )  # fmt: skip
    if _certificate(exc):
        return closed_door(
            url, "The site’s certificate isn’t valid", "Browsers warn before such a site, and crawlers leave it out.",
            "Renew the certificate in your hosting, for every name of the site.",
        )  # fmt: skip
    return Result("reachable", "unknown", _reason(exc))


# --- robots.txt and the sitemap -----------------------------------------------------------


async def _robots(reader: Reader, home: httpx.URL) -> tuple[str, Robots | None, str]:
    """Its address, what is in it, and why that is not known."""
    url = home.copy_with(raw_path=b"/robots.txt", fragment=None)
    try:
        answer = await reader.open(url, ROBOTS_LIMIT)
    except FAILURES as exc:
        return str(url), None, f"robots.txt could not be read. {_reason(exc)}"
    if answer.status == 200:
        text = answer.body.decode("utf-8", "replace")
        return str(url), await asyncio.to_thread(Robots, text), ""
    if 400 <= answer.status < 500:
        return str(url), Robots(), ""  # there is none, so everything is open
    return str(url), None, f"robots.txt could not be read. The server answered {answer.status}"


def _addresses(reader: Reader, answer: web.Answer) -> tuple[bool, list[tuple[str, httpx.URL | None]]]:
    """Whether it lists other sitemaps, and the addresses in it, with those of this site ready to be opened.

    No XML parser: those can be made to hurt. Takes time for a large one, so call it in a thread.
    """
    body = answer.body
    if body.startswith(b"\x1f\x8b"):
        body, _ = web.unpack(body, "gzip", PAGE_LIMIT)
    text = CDATA.sub("", body.decode("utf-8", "replace"))
    found = []
    for match in LOC.finditer(text):
        found.append(unescape(match[1]).strip())
        if len(found) == SITEMAP_ADDRESSES:
            break
    return "<sitemapindex" in text[:5000].lower(), [(address, reader.own(address)) for address in found]


def _joined(home: httpx.URL, address: str) -> str:
    """“Sitemap: /map.xml” should be a whole address, but it is clear what is meant."""
    try:
        return str(home.join(address))
    except (httpx.InvalidURL, ValueError):
        return address


async def _sitemap(reader: Reader, home: httpx.URL, robots: Robots | None) -> tuple[Sitemap, list[httpx.URL]]:
    """What is known about the sitemap, and the pages of this site in it."""
    usual = home.copy_with(raw_path=b"/sitemap.xml", fragment=None)
    said = [_joined(home, address) for address in (robots.sitemaps if robots else [])]
    named = [url for address in said if (url := reader.own(address))]
    places = list(dict.fromkeys([*named[:CHILD_SITEMAPS], usual]))
    result = Sitemap("missing", str(places[0]))
    pages: dict[str, httpx.URL] = {}

    async def look(url: httpx.URL, deeper: bool = True) -> None:
        try:
            answer = await reader.open(url)
            if answer.status in (403, 429) or answer.status >= 500:
                raise web.Refused(f"The server answered {answer.status}")
            if answer.status != 200:
                return
            index, own = await asyncio.to_thread(_addresses, reader, answer)
        except FAILURES as exc:
            if result.state == "missing":
                result.state, result.url = "unknown", str(url)
                said = str(exc) if str(exc).startswith("The server") else _reason(exc)
                result.reason = f"The sitemap could not be read. {said}"
            return
        children = [child for _, child in own if child]
        if index and deeper and children:
            for child in children[:CHILD_SITEMAPS]:
                await look(child, deeper=False)
            return
        if not own:
            return
        if result.state != "found":
            result.state, result.url, result.reason = "found", str(url), ""
        for address, page in own:
            if page is None:
                result.foreign.append(address)
            else:
                result.here += 1
                pages.setdefault(str(page), page)

    try:
        async with asyncio.timeout(SITEMAP_TIME):
            for place in places:
                await look(place)
                if result.state == "found":
                    break
    except TimeoutError:
        if result.state != "found":
            result.state, result.reason = "unknown", "The sitemap took too long to read"
    if result.state == "missing" and said and not named:
        # robots.txt names one, but not on this site. Whoever reads it may find a good one there.
        address = said[0]
        if left_over(address):
            result.state, result.url, result.foreign = "found", str(home.copy_with(raw_path=b"/robots.txt")), [address]
        else:
            result.state, result.reason = "unknown", "robots.txt names a sitemap on another site, and Pass doesn’t go there"
    if result.state == "missing" and robots is None:
        result.state, result.reason = "unknown", "There is none at the usual place, and robots.txt, which may name another, could not be read"
    return result, list(pages.values())


# --- Pages --------------------------------------------------------------------------------


async def _page(reader: Reader, url: httpx.URL, listed: bool) -> Page:
    try:
        answer = await reader.open(url)
    except FAILURES as exc:
        return Page(str(url), listed, problem=_reason(exc))
    else:
        page = await _read(answer, listed=listed, texts=reader.texts)
        if page.read:
            reader.opened.add(page.url)
        return page
    finally:
        reader.opened.tried()


async def _pages(reader: Reader, chosen: list[tuple[httpx.URL, bool]]) -> list[Page]:
    """All of them, also those that did not open in time. A few at once, so that the site does not feel it."""
    slots = asyncio.Semaphore(AT_ONCE)

    async def one(url: httpx.URL, listed: bool) -> Page:
        async with slots:
            return await _page(reader, url, listed)

    tasks = [asyncio.create_task(one(url, listed)) for url, listed in chosen]
    if not tasks:
        return []
    try:
        done, _ = await asyncio.wait(tasks, timeout=PAGES_TIME)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return [
        task.result() if task in done else Page(str(url), listed, problem=_reason(TimeoutError()))
        for task, (url, listed) in zip(tasks, chosen, strict=True)
    ]


async def _read(answer: web.Answer, *, listed: bool = False, home: bool = False, texts: bool = False) -> Page:
    page = Page(str(answer.url), listed, home, status=answer.status, cut=answer.cut, lines=[] if texts else None)
    kind = answer.headers.get("content-type", "text/html")
    if answer.status != 200:
        page.problem = f"answers {answer.status}"
    elif "html" not in kind.lower():
        page.problem = "is no web page"
    else:
        page.robots_header = [said[:META_LIMIT] for said in answer.headers.get_list("x-robots-tag")[:MAX_METAS]]
        if found := CANONICAL.search(answer.headers.get("link", "")[:5000]):
            try:
                page.canonical_header = str(answer.url.join(found[1]))[:MAX_ADDRESS]
            except (httpx.InvalidURL, ValueError):
                page.canonical_header = found[1]
        await asyncio.to_thread(lambda: read_page(page, decode(answer.body, kind)))
    return page


def _key(url: httpx.URL | str) -> str:
    """The same page: a slash at the end and `www.` make no other one of it."""
    parts = urlsplit(str(url))
    return f"{(parts.hostname or '').removeprefix('www.')}{comparable(parts.path.rstrip('/'))}?{parts.query}"


def _choose(reader: Reader, home: Page, start: httpx.URL, listed: list[httpx.URL]) -> tuple[list[tuple[httpx.URL, bool]], int]:
    """Up to ten pages, from the sitemap and from the links of the home page. And how many links there are.

    Notes on the way whether the home page is in the sitemap. Call it in a thread: some sitemaps are large.
    """
    seen = {_key(home.url), _key(start)}
    home.listed = _key(home.url) in {_key(url) for url in listed}

    def pages(urls: list[httpx.URL]) -> list[httpx.URL]:
        """Each page once. Those near the home page come first: they say the most about the site."""
        new = {}
        for url in urls:
            if not NO_PAGE.search(url.path) and (key := _key(url)) not in seen:
                seen.add(key)
                new[key] = url
        return sorted(new.values(), key=lambda url: url.path.rstrip("/").count("/"))

    linked = [url for address in home.links if (url := reader.own(address)) and not url.query]
    linked = [url for url in linked if not NO_PAGE.search(url.path) and not LOGIN.search(url.path)]
    links = len({_key(url) for url in linked})
    in_sitemap, others = pages(listed), pages(linked)
    # A link that leads nowhere is seldom in the sitemap, so some of the ten are kept for the others.
    chosen = [(url, True) for url in in_sitemap[: PAGES - min(LINKS, len(others))]]
    return chosen + [(url, False) for url in others[: PAGES - len(chosen)]], links


def _choose_texts(reader: Reader, home: Page, listed: list[httpx.URL], language: str) -> list[httpx.URL]:
    """The pages that say most to the customers: one copy of each, in their language if there is one.

    Call it in a thread, like `_choose`.
    """
    linked = [url for address in home.links if (url := reader.own(address)) and not url.query]
    copies: dict[str, dict[str, httpx.URL]] = {}
    for url in [httpx.URL(home.url), *listed, *linked]:
        if not NO_PAGE.search(url.path) and not LOGIN.search(url.path):
            about = read_address(str(url))
            copies.setdefault(about.page, {}).setdefault(same_language(about.language), url)

    first = read_address(home.url).page
    chosen = {page: url for page, of in copies.items() if (url := of.get(language) or of.get(""))}
    if not chosen.keys() - {first}:
        # Nothing for these customers: they read what there is.
        chosen = {page: chosen.get(page) or of.get("en") or next(iter(of.values())) for page, of in copies.items()}
    chosen.setdefault(first, httpx.URL(home.url))
    order = sorted(chosen, key=lambda page: (page != first, bool(LEGAL.search(page)), page.count("/")))
    return [chosen[page] for page in order[:PAGES]]


def _others(reader: Reader, home: Page, listed: list[httpx.URL], known: set[str], language: str) -> list[httpx.URL]:
    """The pages of the site that nobody has opened yet, first those in the language of the customers."""
    linked = [url for address in home.links if (url := reader.own(address)) and not url.query]
    left = {_key(url): url for url in [*listed, *linked] if not NO_PAGE.search(url.path) and not LOGIN.search(url.path)}
    order = {key: url for key, url in left.items() if key not in known}
    return sorted(order.values(), key=lambda url: same_language(read_address(str(url)).language) not in ("", language))


async def _texts(
    reader: Reader, home: Page, read: list[Page], chosen: list[httpx.URL], listed: list[httpx.URL], language: str
) -> tuple[list[PageText], list[PageText], bool]:
    """The pages for the customers, all pages that could be read, and whether those are all that there are.

    `chosen`: by `_choose_texts`.
    """
    known = {_key(page.url): page for page in [*read, home]}
    more = await _pages(reader, [(url, False) for url in chosen if _key(url) not in known])
    known |= {_key(page.url): page for page in reversed(more)}
    # An address may not say its language, but the page itself does. And several may lead to one page.
    pages = {_key(page.url): page for url in chosen if (page := known.get(_key(url))) and page.read and page.lines}
    suits = [page for page in pages.values() if same_language(page.lang[:2].lower()) in ("", language)]
    mine = [PageText(page.url, page.title or "", "\n".join(page.lines or ())) for page in suits or pages.values()]

    left = await asyncio.to_thread(_others, reader, home, listed, set(known), language)
    reader.opened.expect(len(left[:MORE]))  # some addresses have turned out to be the same page
    rest = await _pages(reader, [(url, False) for url in left[:MORE]])
    every = {id(page): page for page in [*pages.values(), home, *read, *more, *rest]}
    said = {}
    for page in every.values():
        if page.read:
            text = "\n".join(filter(None, [page.title, *page.metas.get("description", []), *(page.lines or ())]))
            said.setdefault(_key(page.url), PageText(page.url, page.title or "", text))
    cut = any(page.cut or sum(map(len, page.lines or ())) >= LINES_LIMIT for page in every.values())
    whole = len(left) <= MORE and not cut and all(page.read or page.status in (200, 404, 410) for page in every.values())
    return mine, list(said.values()), whole


async def scan(
    address: str, owner: uuid.UUID | None = None, language: str | None = None, opened: Opened | None = None
) -> Scan:
    """Read the site and make all checks. Never raises because of the site.

    `language`: of the customers, two letters. With it, the scan also has the text of the pages for them.
    `opened`: hears of each page as soon as it has been read, and how many are still to come.
    """
    turn = _by_owner.setdefault(owner, asyncio.Lock())
    async with turn, _free, _http() as client:
        return await _scan(client, address, language, opened)


def _judge(site: Site) -> tuple[list[Result], list[dict[str, Any]]]:
    return run_checks(site), owner_decides(site)


async def _scan(
    client: httpx.AsyncClient, address: str, language: str | None, opened: Opened | None
) -> Scan:
    try:
        start = httpx.URL(address)
        reader = Reader(client, start, texts=language is not None, opened=opened)
        answer = await reader.open(start)
        home = await _read(answer, home=True, texts=reader.texts)
    except FAILURES as exc:
        return Scan(not_opened(_why_not(address, exc)), address)
    if answer.status != 200:
        return Scan(not_opened(refused(home.url, answer.status)), home.url)
    if not home.read:
        result = closed_door(
            home.url, "The address doesn’t open a web page", "Crawlers look for a page here and find a file.",
            "Change the site’s address in Pass to the page that visitors open.",
        )  # fmt: skip
        return Scan(not_opened(result), home.url)
    if LOGIN.search(answer.url.path) and not LOGIN.search(start.path):
        result = closed_door(
            home.url, "The site asks for a login", "Without an account there is nothing to read, for people and for crawlers.",
            "If there is a public page, change the site’s address in Pass to that one.", f"goes on to {answer.url.path}",
        )  # fmt: skip
        return Scan(not_opened(result), home.url)
    reader.opened.add(home.url)

    robots_url, robots, robots_reason = await _robots(reader, answer.url)
    sitemap, listed = await _sitemap(reader, answer.url, robots)
    chosen, links = await asyncio.to_thread(_choose, reader, home, start, listed)
    language = language and same_language(language)
    texts = await asyncio.to_thread(_choose_texts, reader, home, listed, language) if language is not None else []
    known = {_key(url) for url in [home.url, *(url for url, _ in chosen), *texts]}
    more = await asyncio.to_thread(_others, reader, home, listed, known, language) if language is not None else []
    reader.opened.expect(len(known) - 1 + len(more[:MORE]))  # the home page is there already
    pages = await _pages(reader, chosen)
    # Several addresses may lead to one page, and a link may lead to a login.
    unique = {
        _key(page.url): page
        for page in reversed(pages)
        if _key(page.url) != _key(home.url) and (page.listed or not LOGIN.search(urlsplit(page.url).path))
    }

    site = Site(
        address, home, list(reversed(unique.values())), robots, robots_url, robots_reason, sitemap,
        small=links < SMALL_SITE,
    )  # fmt: skip
    results, bots = await asyncio.to_thread(_judge, site)
    said = await _texts(reader, home, pages, texts, listed, language) if language is not None else ([], [], False)
    return Scan(results, home.url, len(site.readable), bots, home.lang[:20], *said)
