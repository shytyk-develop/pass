"""What a page says without JavaScript: its text, headings, titles, links and orders to crawlers.

The page comes from somebody else's server and may be made to hurt. Python's own HTML parser needs
minutes for some pages of a few hundred kilobytes, and holds up the whole server meanwhile. This one
goes over the page once, whatever is in it: what is not closed ends the reading.
"""
from __future__ import annotations

import html
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import NamedTuple

import httpx

from app.geo.robots import SEARCH_BOTS

TITLE_LIMIT = 500
MAX_LINKS = 2000
MAX_BLOCKS = 50  # of JSON-LD
MAX_ATTRIBUTES = 100
MAX_ADDRESS = 2000  # a longer one is not opened, and a <base> would make a long one of every link
# Of one name, and characters in each: some are taken apart at every comma.
MAX_METAS, META_LIMIT = 5, 500

CHARSET = re.compile(
    r"utf-?8|utf-16(le|be)?|us-ascii|windows-125\d|iso-8859-\d{1,2}|koi8-[ru]|shift_jis|euc-(jp|kr)"
    r"|gbk|gb2312|gb18030|big5|macintosh"
)
META_CHARSET = re.compile(rb"<meta[^>]{0,200}charset\s{0,5}=\s{0,5}[\"']?([\w-]{1,40})", re.I)

CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]")
# Nobody sees these, but a model reads them, and some turn the text around. Without the two that join letters.
HIDDEN = re.compile("[\u00ad\u061c\u180e\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb\U000e0000-\U000e0fff]")

TAG = re.compile(r"[a-zA-Z][^\s/>]*")
GAP = re.compile(r"[\s/]*")
SPACE = re.compile(r"\s*")
NAME = re.compile(r"=?[^\s/>=]*")
BARE = re.compile(r"[^\s>]*")

# What is between their tags is not markup, or nobody sees it.
CLOSED = {
    name: re.compile(rf"</{name}(?=[\s/>])", re.I)
    for name in (
        "script", "style", "title", "textarea", "noscript", "template", "iframe", "svg", "xmp",
        "noembed", "noframes",
    )
}  # fmt: skip

# Tags that don't end a line. The first ones don't even part two words.
IN_A_WORD = frozenset({"b", "strong", "em", "i", "u", "s", "mark", "small", "sub", "sup", "code", "abbr", "font", "wbr"})
IN_A_LINE = frozenset({"a", "span", "label", "time", "data", "cite", "q", "img", "svg", "script", "style", "noscript", "template"})
LINES_LIMIT = 40_000  # characters of one page

SEEN = {"description", "robots", *(bot.lower() for bot in SEARCH_BOTS)}


class PageText(NamedTuple):
    """What a visitor reads on a page of the live site, line by line."""

    url: str
    title: str
    text: str
    cut: bool = False  # there is more of it on the page


@dataclass
class Page:
    url: str  # the final one
    listed: bool = False  # in the sitemap
    home: bool = False
    # Why it could not be read. `status`: what the server answered, if it did.
    problem: str | None = None
    status: int | None = None
    cut: bool = False  # only the beginning of it was read
    robots_header: list[str] = field(default_factory=list)
    canonical_header: str | None = None

    lang: str = ""
    title: str | None = None
    metas: dict[str, list[str]] = field(default_factory=dict)
    canonical: str | None = None
    h1: list[str] = field(default_factory=list)
    text: int = 0  # characters that a visitor can read
    lines: list[str] | None = None  # that text itself; None: nobody asks for it
    script: bool = False  # there is one, so it may write the text itself
    json_ld: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)  # whole addresses; only of the home page

    @property
    def read(self) -> bool:
        return self.problem is None


def decode(body: bytes, content_type: str) -> str:
    named = re.search(r"charset\s*=\s*[\"']?([\w-]{1,40})", content_type, re.I)
    name = named[1] if named else None
    if name is None and (found := META_CHARSET.search(body[:4096])):
        name = found[1].decode("ascii", "replace")
    name = (name or "utf-8").lower()
    # Only these: Python knows other “encodings” that are slow or no text at all.
    try:
        return body.decode(name if CHARSET.fullmatch(name) else "utf-8", "replace")
    except LookupError:  # such as iso-8859-99
        return body.decode("utf-8", "replace")


def unescape(text: str) -> str:
    try:
        return html.unescape(text)
    except ValueError:  # a character with a number of thousands of digits
        return text


def line(text: str) -> str:
    """In one line and only with what can be seen. Postgres refuses some control characters in JSON."""
    return CONTROL.sub("", " ".join(HIDDEN.sub("", text).split()))


def _attributes(text: str, at: int) -> tuple[dict[str, str], int] | None:
    """From the name of a tag to its end. None: it never ends."""
    found: dict[str, str] = {}
    while True:
        at = GAP.match(text, at).end()
        if at >= len(text):
            return None
        if text[at] == ">":
            return found, at + 1
        name = NAME.match(text, at)
        at = name.end()
        value = ""
        after = SPACE.match(text, at).end()
        if text.startswith("=", after):
            at = SPACE.match(text, after + 1).end()
            quote = text[at : at + 1]
            if quote in ("'", '"'):
                end = text.find(quote, at + 1)
                if end < 0:
                    return None
                value, at = text[at + 1 : end], end + 1
            else:
                bare = BARE.match(text, at)
                value, at = bare[0], bare.end()
        if len(found) < MAX_ATTRIBUTES:
            found.setdefault(name[0].lower(), value)


def tokens(text: str) -> Iterator[tuple[str, str, dict[str, str]]]:
    """("text", what, {}), ("open", tag, attributes) and ("close", tag, {}).

    A tag whose content is no markup comes as ("raw", tag, attributes), and its content as text after it.
    """
    at = 0
    while at < len(text):
        start = text.find("<", at)
        if start < 0:
            yield "text", text[at:], {}
            return
        if start > at:
            yield "text", text[at:start], {}
        if text.startswith("<!--", start):
            end = text.find("-->", start + 2)  # “<!-->” is a whole comment
            if end < 0:
                return
            at = end + 3
            continue
        if text.startswith(("<!", "<?"), start):
            at = text.find(">", start) + 1
            if not at:
                return
            continue
        closing = text.startswith("</", start)
        name = TAG.match(text, start + 1 + closing)
        if name is None:
            yield "text", "<", {}
            at = start + 1
            continue
        tag = name[0].lower()
        ended = _attributes(text, name.end())
        if ended is None:
            return
        attributes, at = ended
        if closing:
            yield "close", tag, {}
        elif tag in CLOSED and not (tag == "svg" and text[at - 2] == "/"):
            end = CLOSED[tag].search(text, at)
            if end is None:
                return
            yield "raw", tag, attributes
            yield "text", text[at : end.start()], {}
            at = end.start()
        else:
            yield "open", tag, attributes


def read_page(page: Page, text: str) -> None:
    """Fill in what the page says. Takes time for a large one, so call it in a thread."""
    base = httpx.URL(page.url)
    based = False
    heading: list[str] | None = None  # the h1 that is open
    raw: str | None = None  # the tag that the next text belongs to
    hrefs: dict[str, None] = {}

    def join(address: str) -> str | None:
        try:
            whole = str(base.join(address.strip()))
        except (httpx.InvalidURL, ValueError):
            return None
        return whole if len(whole) <= MAX_ADDRESS else None

    parts: list[str] = []  # of the line that is being read
    room = LINES_LIMIT if page.lines is not None else 0

    def end_line() -> None:
        nonlocal room
        if room > 0 and (whole := line("".join(parts))[:room]):
            page.lines.append(whole)
            room -= len(whole)
        parts.clear()

    canonical = None
    data = False
    for kind, what, a in tokens(text):
        if kind != "text" and what in IN_A_LINE:
            parts.append(" ")
        elif kind != "text" and what not in IN_A_WORD:
            end_line()
        if kind == "text":
            if raw is None:
                words = unescape(what)
                page.text += len(line(words))
                if room > 0:
                    parts.append(words)
                if heading is not None:
                    heading.append(words)
            elif raw == "title" and page.title is None:
                page.title = line(unescape(what[: 4 * TITLE_LIMIT]))[:TITLE_LIMIT]
            elif raw == "script" and data and len(page.json_ld) < MAX_BLOCKS:
                page.json_ld.append(what)
            raw = None
            continue
        raw = what if kind == "raw" else None
        if kind == "raw":
            data = a.get("type", "").split(";")[0].strip().lower() == "application/ld+json"
            page.script = page.script or (what == "script" and not data)
        elif kind == "close":
            if what == "h1" and heading is not None:
                page.h1.append(line(" ".join(heading))[:TITLE_LIMIT])
                heading = None
        elif what == "html":
            page.lang = page.lang or line(a.get("lang") or a.get("xml:lang") or "")
        elif what == "base" and not based and a.get("href"):
            based = True
            base = httpx.URL(join(unescape(a["href"])) or page.url)
        elif what == "meta":
            name = a.get("name", "").strip().lower()
            if name in SEEN and len(said := page.metas.setdefault(name, [])) < MAX_METAS:
                said.append(line(unescape(a.get("content", "")[:META_LIMIT])))
        elif what == "link":
            if "canonical" in a.get("rel", "").lower().split() and a.get("href") and not canonical:
                canonical = unescape(a["href"])
        elif what == "a":
            if page.home and 0 < len(a.get("href", "")) <= MAX_ADDRESS and len(hrefs) < MAX_LINKS:
                hrefs[unescape(a["href"])] = None
        elif what == "h1":
            heading = [unescape(a.get("aria-label", ""))]
        elif what == "img" and heading is not None:
            heading.append(unescape(a.get("alt", "")))
    end_line()
    if heading is not None:  # not closed, but the browser shows it
        page.h1.append(line(" ".join(heading))[:TITLE_LIMIT])
    page.h1 = [h for h in page.h1 if h]
    page.canonical = (join(canonical) or canonical[:MAX_ADDRESS]) if canonical else page.canonical_header
    page.links = [address for address in map(join, hrefs) if address]
