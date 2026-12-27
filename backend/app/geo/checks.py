"""The checks, on what app/geo/scan.py has read from the live site. No network here.

A check has passed, has failed, or could not be made. The last one is never counted as a problem of the
site. What has failed becomes a finding with the same parts as in an agent's report (report.schema.json).
Only its places are addresses of the live site and not files, and the names of the checks are others.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from app.geo.addresses import read as read_address
from app.geo.pages import MAX_ADDRESS, Page, line
from app.geo.robots import SEARCH_BOTS, Robots, comparable

# Only shown: whether to let them in is up to the owner. Google-Extended is a name in robots.txt, not a
# crawler, and covers more than training: https://developers.google.com/crawling/docs/google-extended
OWNER_DECIDES = {"GPTBot": "training", "ClaudeBot": "training", "Google-Extended": "gemini"}

MAX_PLACES = 10
QUOTE = 200
# With less text than this and no h1, a page that has scripts is most likely drawn by them.
LITTLE_TEXT = 200
# https://developers.google.com/search/docs/crawling-indexing/sitemaps/overview: a small site whose pages
# link to each other can do without. How many pages there are is not known, only the links.
SMALL_SITE = 50

# Left over from development. A name without a dot, such as “localhost” or “undefined”, is one too.
LEFT_OVER = re.compile(r"^[^.]*$|^(127|10|192\.168)\.[\d.]+$|^0\.0\.0\.0$|\.local(host)?$|(^|\.)example\.(com|org|net)$")
# Parts of a site for those who have an account or buy something. Nobody has to find them.
NOT_FOR_SEARCH = re.compile(r"^/(?:[a-z]{2}/)?(?:app|dashboard|account|admin|cart|checkout|sign-?up|register)(?:/|$)", re.I)


@dataclass
class Sitemap:
    state: str = "unknown"  # found, missing, or unknown
    url: str = ""
    reason: str = ""  # why it is unknown
    here: int = 0  # addresses of this site in it
    foreign: list[str] = field(default_factory=list)  # and of others


@dataclass
class Site:
    """What was read. `home` has a problem when the site could not be opened: then there is no more."""

    url: str
    home: Page
    pages: list[Page] = field(default_factory=list)  # without the home page
    robots: Robots | None = None  # None: could not be read
    robots_url: str = ""
    robots_reason: str = ""
    sitemap: Sitemap = field(default_factory=Sitemap)
    small: bool = True

    @property
    def readable(self) -> list[Page]:
        return [page for page in (self.home, *self.pages) if page.read]


@dataclass
class Finding:
    check: str
    severity: str
    title: str
    places: list[dict[str, str]]
    why: str
    fix: str
    fixable_by: str = "agent"

    @property
    def key(self) -> str:
        """The next check knows the finding again by this. What the owner has to do is another problem than
        what an agent can: a site that asks for a login has nothing to do with its broken links."""
        return self.check if self.fixable_by == "agent" else f"{self.check}:{self.fixable_by}"

    @property
    def data(self) -> dict[str, Any]:
        return {
            "title": line(self.title)[:80],
            "places": self.places[:MAX_PLACES],
            "why": line(self.why)[:400],
            "fix": line(self.fix)[:400],
            "fixable_by": self.fixable_by,
            "ask": [],
        }


@dataclass
class Result:
    check: str
    status: str  # passed, failed or unknown
    note: str = ""  # why it is unknown, or what else there is to say
    finding: Finding | None = None


def left_over(url: str) -> bool:
    try:
        return bool(LEFT_OVER.search(urlsplit(url).hostname or ""))
    except ValueError:
        return True


def at(url: str, quote: str = "") -> dict[str, str]:
    # The whole address: a part of it would lead elsewhere.
    return {"url": url[:MAX_ADDRESS], "quote": line(quote)[:QUOTE]}


def _pages(n: int) -> str:
    return "1 page" if n == 1 else f"{n} pages"


def _passed(check: str, note: str = "") -> Result:
    return Result(check, "passed", note)


def _unknown(check: str, note: str) -> Result:
    return Result(check, "unknown", note)


def _failed(check: str, severity: str, title: str, places: Iterable[dict], why: str, fix: str, fixable_by: str = "agent") -> Result:
    return Result(check, "failed", "", Finding(check, severity, title, list(places), why, fix, fixable_by))


# --- What a page tells crawlers -----------------------------------------------------------

# Orders that have a value of their own after the colon. Any other word before one is a crawler's name.
WITH_VALUE = {"max-snippet", "max-image-preview", "max-video-preview", "unavailable_after"}
WATCHED = {"robots", *(bot.lower() for bot in SEARCH_BOTS)}


def _orders(value: str, name: str) -> Iterable[tuple[str, str]]:
    """(crawler, order) of one robots tag or X-Robots-Tag header. `name`: who it is for, unless it says so."""
    for part in value.lower().split(","):
        head, colon, rest = part.partition(":")
        if colon and head.strip() not in WITH_VALUE:
            name, part = head.strip(), rest
        yield name, re.sub(r"\s", "", part)


def closed(page: Page) -> tuple[str, str] | None:
    """What keeps the page out of search, or its text out of answers: the kind and the words for it."""
    said: dict[str, tuple[str, str]] = {}  # the order → where it is
    for name in filter(WATCHED.__contains__, page.metas):
        for value in page.metas[name]:
            said |= {o: (f'meta name="{name}"', value) for bot, o in _orders(value, name) if bot in WATCHED}
    for value in page.robots_header:
        said |= {o: ("", value) for bot, o in _orders(value, "robots") if bot in WATCHED}
    for kind, orders in (("noindex", ("noindex", "none")), ("nosnippet", ("nosnippet", "max-snippet:0"))):
        for order in orders:
            if order in said:
                tag, value = said[order]
                return kind, f'<{tag} content="{value}">' if tag else f"X-Robots-Tag: {value}"
    return None


def _who(pages: list[Page], one: str = "has", more: str = "have") -> str:
    """“The home page has”, “1 page has”, “3 pages have”."""
    if len(pages) == 1:
        return f"{'The home page' if pages[0].home else '1 page'} {one}"
    return f"{len(pages)} pages {more}"


def _public(site: Site) -> list[Page]:
    """Pages that are meant to be found: the home page and what the sitemap lists.

    Without a sitemap nobody has said which ones those are. Then it is every page that the home page links
    to, but for those that say noindex or are clearly for something else.
    """

    def meant(page: Page) -> bool:
        if site.sitemap.here or NOT_FOR_SEARCH.search(urlsplit(page.url).path):
            return False
        return (closed(page) or ("",))[0] != "noindex"

    return [p for p in site.readable if p.home or p.listed or meant(p)]


# --- The checks ---------------------------------------------------------------------------


def closed_door(url: str, title: str, why: str, fix: str, quote: str = "") -> Result:
    """The site does not open, and no change to its files would help."""
    return _failed("reachable", "blocker", title, [at(url, quote)], why, fix, "owner")


def refused(url: str, status: int) -> Result:
    """The home page answered with something else than a page."""
    if status in (403, 429):
        why = f"The site turned Pass away ({status}). It may do so with every crawler, or only with Pass"
        return _unknown("reachable", why)
    title = {
        401: "The site asks for a login",
        404: "There is no page at the site’s address",
        410: "There is no page at the site’s address",
    }.get(status, f"The site answers with an error ({status})" if status >= 500 else f"The site answers {status} instead of a page")
    if status == 401:
        why = "Nobody without access can read the site, and neither can any crawler."
        fix = "Make the site public in the settings of your hosting. On Vercel that is Deployment Protection."
    else:
        why = "Visitors and crawlers find nothing to read there."
        fix = "Open the address yourself. If it is right, look at the last deployment and the logs in your hosting."
    return closed_door(url, title, why, fix, f"answers {status}")


def _unread(pages: list[Page]) -> list[Page]:
    """Pass was turned away, or it took too long. Others may see more."""
    return [p for p in pages if not p.read and p.status in (None, 403, 429)]


def _first(pages: list[Page]) -> str:
    return f"{_path(pages[0].url)[:100]}: {pages[0].problem}"


def check_reachable(site: Site) -> Result:
    broken = [p for p in site.pages if not p.listed and p.status and (p.status in (404, 410) or p.status >= 500)]
    if broken:
        return _failed(
            "reachable", "important",
            f"The home page links to {_pages(len(broken))} that {'does' if len(broken) == 1 else 'do'} not open",
            [at(p.url, f"answers {p.status}") for p in broken],
            "A crawler finds pages by following links. Behind these there is nothing to read.",
            "Each link leads to a page that opens. Correct the address or remove the link.",
        )  # fmt: skip
    unread = _unread([p for p in site.pages if not p.listed])
    return _passed("reachable", f"Pass couldn’t open {_pages(len(unread))} that it links to. {_first(unread)}" if unread else "")


def check_search_bots(site: Site) -> Result:
    if site.robots is None:
        return _unknown("search_bots", site.robots_reason)
    # A page that is only linked may be closed on purpose.
    paths = {p.url: _path(p.url) for p in site.readable if p.home or p.listed}
    shut = {bot: [url for url, path in paths.items() if not site.robots.allows(bot, path)] for bot in SEARCH_BOTS}
    bots = [bot for bot in SEARCH_BOTS if shut[bot]]
    if not bots:
        return _passed("search_bots")
    home = any(site.home.url in shut[bot] for bot in bots)
    names = ", ".join(bots)
    if len(bots) == len(SEARCH_BOTS):
        title = "robots.txt keeps out every search crawler that Pass checks"
    else:
        title = f"robots.txt keeps out {bots[0]}" + (f" and {len(bots) - 1} more" if len(bots) > 1 else "")
    if not home:
        title = title.replace("keeps out", "closes pages of the sitemap to")
    rules = {rule.text: None for bot in bots for url in shut[bot] if (rule := site.robots.rule(bot, paths[url]))}
    return _failed(
        "search_bots", "blocker" if home else "important", title,
        [at(site.robots_url, rule) for rule in rules],
        f"These crawlers may not read {'the home page' if home else 'pages that the sitemap lists'}: {names}. "
        "What they can’t read, their assistants can’t quote.",
        f"In robots.txt, let in {names}{'' if home else ' to the pages that the sitemap lists'}. Leave every other rule as it is.",
    )  # fmt: skip


def check_indexable(site: Site) -> Result:
    found = [(p, said) for p in site.readable if (p.home or p.listed) and (said := closed(p))]
    if not found:
        return _passed("indexable")
    hidden = [(p, said) for p, said in found if said[0] == "noindex"]
    some = hidden or found
    what = "is closed to search" if hidden else "forbids quoting its text"
    title = f"The home page {what}" if any(p.home for p, _ in some) else f"{_pages(len(some))} of the sitemap: {'closed to search' if hidden else 'quoting is forbidden'}"
    return _failed(
        "indexable", "blocker", title, [at(p.url, quote) for p, (_, quote) in found],
        "Search engines leave out a page that says noindex." if hidden
        else "With nosnippet or max-snippet:0, search engines and their assistants may not show any text of the page.",
        "These pages are sent without noindex, nosnippet and max-snippet:0, in the HTML and in the X-Robots-Tag header.",
    )  # fmt: skip


def check_text_in_html(site: Site) -> Result:
    pages = [p for p in _public(site) if not p.cut or (p.text >= LITTLE_TEXT and p.h1)]
    if not pages:
        return _unknown("text_in_html", "The page is too large to read")
    empty = [p for p in pages if p.script and p.text < LITTLE_TEXT and not p.h1]
    if empty:
        return _failed(
            "text_in_html", "blocker", f"{_who(empty)} almost no text without JavaScript",
            [at(p.url, f"{p.text} characters of text without JavaScript") for p in empty],
            "Most AI crawlers do not run JavaScript. For them there is next to nothing on these pages.",
            "The heading and the main text are in the HTML that the server sends.",
        )  # fmt: skip
    if bare := [p for p in pages if not p.h1]:
        return _failed(
            "text_in_html", "important",
            f"{_who(bare)} no main heading",
            [at(p.url) for p in bare],
            "The h1 says what the page is about. Without it a crawler has to guess.",
            "Each page has one h1 that names its subject. If a heading looks like one already, only its tag changes.",
        )  # fmt: skip
    return _passed("text_in_html")


def _own(site: Site, check: str, of: Any, name: str, why: str, fix: str) -> Result:
    """Each page has it, and no two pages have the same."""
    # Two addresses of one page: the canonical one speaks for both.
    pages = [p for p in _public(site) if p.home or not p.canonical or _same(p.canonical, p.url)]
    missing = [p for p in pages if not of(p)]
    same: dict[str, list[Page]] = {}
    for p in pages:
        if of(p):
            same.setdefault(of(p).casefold(), []).append(p)
    # One page in several languages is one page. check_translated looks at those.
    groups = [group for group in same.values() if len({read_address(p.url).page for p in group}) > 1]
    repeated = [p for group in groups for p in group]
    if not missing and not repeated:
        return _passed(check)
    if missing:
        title = f"{_who(missing)} no {name}"
    else:
        title = f"{_pages(len(repeated))} have the same {name}" + (" as another one" if len(groups) > 1 else "")
    return _failed(check, "important", title, [at(p.url, of(p) or "") for p in missing + repeated], why, fix)


def check_title(site: Site) -> Result:
    return _own(
        site, "title", lambda p: p.title, "title",
        "The title is the first thing that a search engine or an assistant reads about a page.",
        "Every page has a title of its own that names its subject and then the site.",
    )  # fmt: skip


def check_description(site: Site) -> Result:
    return _own(
        site, "description", lambda p: next(filter(None, p.metas.get("description", [])), ""), "description",
        "The description tells in a sentence what one finds on the page, before anybody opens it.",
        "Every page has a meta description of its own: one or two sentences on what is there.",
    )  # fmt: skip


def check_translated(site: Site) -> Result:
    """The same page in two languages, under one title."""
    copies: dict[str, list[Page]] = {}
    for p in _public(site):
        if p.title:
            copies.setdefault(read_address(p.url).page, []).append(p)

    def language(p: Page) -> str:
        return read_address(p.url).language or p.lang[:2].lower()

    left = []
    for group in copies.values():
        for title in dict.fromkeys((p.title or "").casefold() for p in group):
            alike = [p for p in group if (p.title or "").casefold() == title]
            if len({language(p) for p in alike}) > 1:
                left.append(alike)
    if not left:
        return _passed("translated")
    title = "1 page has" if len(left) == 1 else f"{len(left)} pages have"
    return _failed(
        "translated", "nice", f"{title} the same title in several languages",
        [at(p.url, p.title or "") for alike in left for p in alike],
        "The title tells people and assistants what the page is about, in the language that they search in.",
        "The title of each page is in the language of its text. A name stays as it is.",
    )  # fmt: skip


def check_sitemap(site: Site) -> Result:
    found = site.sitemap
    if found.state == "unknown":
        return _unknown("sitemap", found.reason)
    if found.state == "missing":
        return _failed(
            "sitemap", "nice" if site.small else "important", "There is no sitemap", [at(found.url)],
            "A sitemap lists the pages, so that a crawler finds those that few links lead to."
            + (" A small site whose pages link to each other does well without it." if site.small else ""),
            "sitemap.xml lists the public pages with the site’s real address, and robots.txt names it.",
        )  # fmt: skip
    if found.foreign and not found.here:
        host, ours = _name(found.foreign[0]), left_over(found.foreign[0])
        return _failed(
            "sitemap", "important", "The sitemap lists another address" + (f": {host}" if host else ""), [at(found.url, found.foreign[0])],
            "Crawlers ignore pages of another site in a sitemap, so this one does nothing.",
            "The sitemap lists the pages with the site’s real address." if ours
            else f"If {host or 'that'} is the site’s real address, change it in Pass. If not, ask in the chat to put the right one into the sitemap.",
            "agent" if ours else "owner",
        )  # fmt: skip
    listed = [p for p in (site.home, *site.pages) if p.listed]
    dead = [p for p in listed if p.status and p.status not in (200, 403, 429)]
    if dead:
        return _failed(
            "sitemap", "important", f"The sitemap lists {_pages(len(dead))} that {'does' if len(dead) == 1 else 'do'} not open",
            [at(p.url, f"answers {p.status}") for p in dead],
            "Crawlers trust a sitemap less when its addresses lead nowhere.",
            "Every address in the sitemap opens. Leave out pages that are gone or need a login.",
        )  # fmt: skip
    if unread := _unread(listed):
        note = f"Pass couldn’t open {_pages(len(unread))} that it lists, so nothing is known about them. {_first(unread)}"
        return _unknown("sitemap", note)
    return _passed("sitemap")


def check_canonical(site: Site) -> Result:
    pages = _public(site)
    away = [p for p in pages if p.canonical and not _same(p.canonical, p.url)]
    elsewhere = [p for p in away if _host(p.canonical or "") != _host(p.url)]
    # A text that is only linked may well come from another site and name that one.
    elsewhere = [p for p in elsewhere if p.home or p.listed or left_over(p.canonical or "")]
    if elsewhere:
        host, ours = _name(elsewhere[0].canonical or ""), left_over(elsewhere[0].canonical or "")
        return _failed(
            "canonical", "important", f"{_who(elsewhere, 'names', 'name')} another address" + (f": {host}" if host else ""),
            [at(p.url, p.canonical or "") for p in elsewhere],
            "The canonical address says which page counts. Search engines then show that one and not this.",
            "The canonical address of each page is its own, with the site’s real address." if ours
            else f"If {host or 'that'} is the site’s real address, change it in Pass. If not, ask in the chat to correct the canonical addresses.",
            "agent" if ours else "owner",
        )  # fmt: skip
    # The address of a page that is only linked may well be a second one of another page.
    if wrong := [p for p in away if p.home or p.listed]:
        return _failed(
            "canonical", "important", f"{_who(wrong, 'names', 'name')} another page as the original",
            [at(p.url, p.canonical or "") for p in wrong],
            "The canonical address says which page counts. Search engines then leave this one out.",
            "The canonical address of each page is its own.",
        )  # fmt: skip
    if missing := [p for p in pages if not p.canonical]:
        return _failed(
            "canonical", "nice", f"{_who(missing)} no canonical address", [at(p.url) for p in missing],
            "It tells which address counts when one page opens under several.",
            "Each page names its own address as the canonical one, with the site’s real address.",
        )  # fmt: skip
    return _passed("canonical")


def check_language(site: Site) -> Result:
    if missing := [p for p in _public(site) if not p.lang]:
        return _failed(
            "language", "nice", f"{_who(missing, 'doesn’t', 'don’t')} say what language the text is in", [at(p.url) for p in missing],
            "The lang attribute tells crawlers and screen readers which language the text is in.",
            "The html tag of each page has a lang attribute with the language of its text.",
        )  # fmt: skip
    return _passed("language")


def check_json_ld(site: Site) -> Result:
    broken = [(p, wrong) for p in _public(site) for block in p.json_ld if (wrong := _broken(block)) is not None]
    if broken:
        return _failed(
            "json_ld", "nice", "Structured data can’t be read", [at(p.url, quote) for p, quote in broken],
            "JSON-LD with a mistake is ignored as a whole.",
            "The JSON-LD is valid JSON and says only what the page shows.",
        )  # fmt: skip
    return _passed("json_ld", "" if any(p.json_ld for p in site.readable) else "There is none, which is fine")


def _broken(block: str) -> str | None:
    """The place where the JSON stops making sense, or None when it is fine."""
    try:
        json.loads(block)
    except json.JSONDecodeError as exc:
        return block[max(0, exc.pos - 60) : exc.pos + 60] or "empty"
    except (ValueError, RecursionError):
        return block[:120]
    return None


# --- Addresses ----------------------------------------------------------------------------


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").removeprefix("www.").rstrip(".")
    except ValueError:
        return ""


def _name(url: str) -> str:
    """The host, for people; empty if there is none. It gets into titles, which agents read as well, so
    whatever else a site has written there stays out."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        host = ""
    return host if re.fullmatch(r"[\w.-]{1,60}", host) else ""


def _path(url: str) -> str:
    parts = urlsplit(url)
    return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


def _same(one: str, other: str) -> bool:
    """The same page: `www.`, https and a slash at the end make no other one of it."""
    try:
        paths = [comparable(urlsplit(url).path.rstrip("/")) for url in (one, other)]
    except ValueError:
        return False
    return _host(one) == _host(other) and paths[0] == paths[1]


# --- All together -------------------------------------------------------------------------

JUDGE = {
    "reachable": check_reachable,
    "search_bots": check_search_bots,
    "indexable": check_indexable,
    "text_in_html": check_text_in_html,
    "title": check_title,
    "description": check_description,
    "translated": check_translated,
    "sitemap": check_sitemap,
    "canonical": check_canonical,
    "language": check_language,
    "json_ld": check_json_ld,
}


def run_checks(site: Site) -> list[Result]:
    return [judge(site) for judge in JUDGE.values()]


def not_opened(home: Result) -> list[Result]:
    """`home`: why the site itself could not be read. Nothing else is known then."""
    return [home, *(_unknown(name, "The site didn’t open") for name in JUDGE if name != "reachable")]


def owner_decides(site: Site) -> list[dict[str, Any]]:
    """Whether the home page is open to the crawlers that are not about search."""
    if site.robots is None:
        return []
    path = _path(site.home.url)
    return [{"name": n, "use": use, "allowed": site.robots.allows(n, path)} for n, use in OWNER_DECIDES.items()]
