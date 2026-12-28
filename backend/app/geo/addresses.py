"""Which addresses are one page in several languages, and which of these languages an address names.

The same rules as `RULES` in app/templates/pass-agent.yml, where they are written for jq: Pass picks the pages
that it sends along by them, and the workflow counts the pages that the agent has opened.
"""
from __future__ import annotations

import re
from typing import NamedTuple

LANGUAGES = (
    "ar|bg|bn|ca|cs|cy|da|de|el|en|es|et|eu|fa|fi|fr|ga|gl|he|hi|hr|hu|hy|id|is|it|ja|ka|kk|ko|lb|lt|lv|mk|ms|mt"
    "|nb|nl|nn|no|pl|pt|ro|ru|sk|sl|sq|sr|sv|th|tr|uk|ur|uz|vi|zh"
)
_ONE = f"({LANGUAGES})"
_REGION = "[-_](?:[a-z]{2}|hans|hant|419)"

_ADDRESS = re.compile(r"https?://(?:www\.)?([^/?#@\s]+)((?:[/?][^#\s]*)?)(?:#\S*)?", re.I)
_SUBDOMAIN = re.compile(rf"^{_ONE}(?:{_REGION})?\.(?=[^.]+\.[^.]+)")
_FIRST = re.compile(rf"^/{_ONE}(?=[/?]|$)", re.I)
_LOCALE = re.compile(rf"/{_ONE}{_REGION}(?=[/?]|$)", re.I)
_FILE = re.compile(rf"\.{_ONE}(?:{_REGION})?(?=\.html?(?:\?|$))", re.I)
_QUERY = re.compile(r"(?<=[?&])(?:lang|language|locale|hl)=([^&]*)(?:&|$)", re.I)


# Pages that say nothing about what the site offers. They come last in an audit.
LEGAL = re.compile(
    r"privacy|(?:^|[/-])your-rights(?:$|[/.-])|(?:jouw|uw|je)-rechten|ihre-rechte|vos-droits"
    r"|cookie|terms|disclaimer|legal|gdpr|imprint|impressum|datenschutz|(?:^|[/-])agb(?:$|[/.-])|voorwaarden"
    r"|confidentialit|mentions-legales|condiciones|aviso-legal|politica-de|informativa|regulamin|polityka|ochrana-osobnich",
    re.I,
)


class Address(NamedTuple):
    site: str
    page: str  # with the site; the same for all copies in other languages
    language: str  # two letters, or empty when the address does not say


NONE = Address("", "", "")


def read(url: str) -> Address:
    """All of it is empty if this is no address of a page."""
    found = _ADDRESS.fullmatch(url) if len(url) <= 1000 else None
    if found is None:
        return NONE
    host, rest = found[1].lower(), found[2].removesuffix("/")
    named: list[str] = []

    def note(match: re.Match[str]) -> str:
        named.append(match[1][:2].lower())
        return ""

    host = _SUBDOMAIN.sub(note, host, count=1)
    rest = _FIRST.sub(note, rest, count=1)
    rest = _LOCALE.sub(note, rest)
    rest = _FILE.sub(note, rest, count=1)
    rest = _QUERY.sub(note, rest)
    rest = re.sub(r"[?&]$", "", rest).removesuffix("/")
    return Address(host, host + rest, next(filter(None, named), ""))


def same_language(code: str) -> str:
    """Sites say `no` as often as `nb`, and who reads one of the Norwegian ones reads the others."""
    return "nb" if code in ("no", "nn") else code


# Social networks and other platforms, where many have a page. Such a page is somebody's, but the platform is not.
_PLATFORMS = re.compile(
    r"(?:[\w-]+\.)*(?:facebook|fb|instagram|threads|linkedin|xing|x|twitter|tiktok|youtube|vimeo|snapchat|reddit|whatsapp|vk|github"
    r"|behance|dribbble|soundcloud|apple|booking|upwork|fiverr)\.com|(?:[\w-]+\.)*(?:threads\.net|youtu\.be|t\.me|wa\.me|ok\.ru|goo\.gl)"
    # These have another ending in many countries.
    r"|(?:[\w-]+\.)*(?:google|pinterest|tripadvisor|trustpilot|yelp|airbnb|amazon|ebay|eventbrite)\.(?:com?\.)?[a-z]{2,3}"
    # Here a name in front makes a site of its own: bean.tumblr.com.
    r"|(?:tumblr|medium|substack|etsy)\.com|linktr\.ee"
)


def is_page_on_platform(url: str) -> bool:
    """Whether this is only somebody's page on a site of many, such as a profile. The home page of a platform is the platform."""
    found = read(url)
    return found.page != found.site and bool(_PLATFORMS.fullmatch(found.site))


def is_of(url: str, site: str) -> bool:
    """Whether the address is a page of this site, or of a part of it such as blog.example.com."""
    host = read(url).site
    return bool(site) and (host == site or host.endswith(f".{site}"))


_WORD = re.compile(r"[^\W_]+")


def asked(text: str) -> str:
    """One question, whatever its capital letters, quotes and spaces: `asked` in the workflow."""
    return " ".join(_WORD.findall(text.lower()))
