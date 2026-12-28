"""Asks Google and the AI assistants through Olostep what customers would ask them. No AI here, and nothing of the site's code.

The same text is in pass-agent.yml, as OLOSTEP: there it runs in the two jobs that have the key and nothing else. After a
change, run `python -m app.geo.olostep_copy`. On your own computer: `python3 olostep.py try --help`.

Whatever it gets it takes for a stranger's words: it is measured, cut and written down as data. The key comes from
OLOSTEP_API_KEY only. It is never printed and never written, and neither is what Olostep says about a mistake.
What has been paid for is written into the file `--out` at once. With that file the script goes on where it stopped.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

API = "https://api.olostep.com"
GOOGLE = "@olostep/google-search"
ENGINES = {
    "overview": ("@olostep/google-ai-overview-results", "https://www.google.com/search?q={q}&gl={gl}&hl={hl}"),
    "aimode": ("@olostep/google-aimode-results", "https://www.google.com/aimode?q={q}&gl={gl}&hl={hl}"),
    "chatgpt": ("@olostep/chatgpt-results", "https://chatgpt.com/?q={q}"),
}
SEARCH = ENGINES["overview"][1]
GOOGLE_CREDITS, ANSWER_CREDITS = 1, 3  # for one question
WAIT, EVERY = 180, 10  # seconds: how long a job waits for the assistants, and how often it looks

MAX_QUESTIONS, MAX_TEXT, MAX_QUERY, MAX_WORDS = 10, 200, 80, 5
MAX_NAMES, MAX_NAME = 5, 80
MAX_RESULTS, MAX_SOURCES, MAX_ANSWER = 10, 20, 2000
MAX_ADDRESS, MAX_TITLE, MAX_SNIPPET = 1000, 200, 300
MAX_CREDITS = 100_000  # that one batch can take: more than that is no number to go by
MAX_BODY, MAX_FILE = 12_000_000, 190_000  # bytes
AT_ONCE = 2  # the free plan allows few requests at the same time
TRIES, PAUSES, LONGEST_PAUSE = 3, (5, 15), 60
GOOGLE_TIME = 360  # seconds. After that nobody waits for the results of Google
MAX_LINKS, LINK_WAIT, LINKS_TIME = 60, 5, 30  # of Google's own links: how many are followed, and seconds for one and for all

# Google has names of its own for a few.
GL = {"GB": "uk"}
HL = {"nb": "no", "nn": "no", "zh": "zh-CN", "he": "iw"}

ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
# Not U+200C and U+200D: Persian, Hindi and others are written with them. No address has them.
HIDDEN = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\u200b\u200e\u200f\u2028-\u202e\u2060-\u206f\ufeff\U000e0000-\U000e007f]")
JOINER = re.compile("[\u200c\u200d]")
# What looks like a key: CHECK_FOR_SECRETS in the workflow, which lets no file with one out. A stranger's page may have
# one, and all that was paid for would be lost with it. So it is taken out here.
SECRET = re.compile(
    r"sk-ant-[\w-]{10,}|(?:gh[posu]_|github_pat_)[\w-]{10,}|sk-(?:proj|svcacct|admin)-[\w-]{20,}"
    r"|AIza[\w-]{35,}|AQ\.Ab[\w-]{20,}", re.ASCII,
)
MARK = re.compile(r" ?\[Highlight (?:start|end)\]", re.I)  # Google AI Mode has these in its text
NO_OVERVIEW = re.compile(r"no.ai.overview", re.I)  # what Olostep says when Google shows none
AD = re.compile(r"https?://(?:(?:[\w-]+\.)*(?:googleadservices\.com|doubleclick\.net)|(?:www\.)?google\.[a-z.]+/(?:aclk|pagead))\b", re.I)
# How else a name is written: with another hyphen or apostrophe, a letter that is no plain one with a mark on it, or a
# sign that only says how the text looks.
ALIKE = str.maketrans({"’": "'", "ʼ": "'", "‐": "-", "‑": "-", "–": "-", "ł": "l", "ø": "o", "đ": "d", "ı": "i", "æ": "ae", "œ": "oe"} | dict.fromkeys("*_`~\\¹²³"))
MARKS = re.compile("[\u0300-\u036f]")  # over and under Latin, Greek and Cyrillic letters, once they stand apart
HYPHEN = re.compile(r"(?<=\w)-(?=\w)")
PAGE = re.compile(r"\.[a-z]{2,}/", re.I)  # in a word: it is an address without https
LINK = re.compile(r"https?://[^\s<>()\[\]\"'`|\\]+(?:\([^\s<>()]*\)[^\s<>()\[\]\"'`|\\]*)*", re.I)


class Trouble(Exception):
    """`reason`: one word for Pass. `unsure`: it may have been done, and paid for, all the same.
    `credits`: what Olostep itself says that it took. None: it does not say."""

    def __init__(self, reason: str, unsure: bool = False, credits: float | None = None) -> None:
        super().__init__(reason)
        self.reason, self.unsure, self.credits = reason, unsure, credits


# With these there is no point in asking for anything else.
FOR_ALL = {"no_olostep_key", "olostep_key", "olostep_credits", "olostep_limit"}


# --- Olostep ------------------------------------------------------------------------------


class _Stay(urllib.request.HTTPRedirectHandler):
    """The key would go along to wherever a redirect leads."""

    def redirect_request(self, *_):
        return None


def _certificates() -> ssl.SSLContext:
    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"] and Path("/etc/ssl/cert.pem").exists():
        context.load_verify_locations("/etc/ssl/cert.pem")  # Python from python.org on a Mac comes without any
    return context


def _why(status: int, answer: dict) -> str:
    """A wrong key and an empty account can have the same number, 402. The answer itself tells them apart."""
    code = answer.get("code")
    if status == 401 or code == "invalid_api_key" or answer.get("invalid_api_key") is True:
        return "olostep_key"
    if status == 402:
        return "olostep_credits"
    if status == 429:
        return "olostep_limit"
    if status in (404, 410):
        return "olostep_gone"
    if status == 400 and any(one.get("field") == "country" for one in _list(answer.get("errors"))):
        return "olostep_country"
    return "olostep_down" if status >= 500 else "olostep_refused"


def _credits(answer: dict) -> float | None:
    paid = answer.get("credits_consumed")
    return paid if isinstance(paid, (int, float)) and not isinstance(paid, bool) and 0 <= paid <= MAX_CREDITS else None


class Olostep:
    """`keep`: gets the name and the bytes of every answer. `try` has it, to see what Olostep really sends."""

    def __init__(self, key: str, keep=None, pause=time.sleep) -> None:
        self.key = "".join(key.split())
        if not self.key:
            raise Trouble("no_olostep_key")
        if not re.fullmatch(r"[\x21-\x7e]{1,300}", self.key):
            raise Trouble("olostep_key")
        # Only tests have another address, and only on this computer.
        here = os.environ.get("OLOSTEP_TEST_URL", "")
        self.url = here if re.fullmatch(r"http://127\.0\.0\.1:\d+", here) else API
        self.real = self.url == API
        self.wait, self.every = (WAIT, EVERY) if self.real else (0.4, 0.05)
        self.keep, self.pause, self.until, self.prefix = keep, pause, None, ""
        self.ways: dict[str, str | None] = {}
        self.links, self.links_time = threading.Lock(), 0.0
        self.opener = urllib.request.build_opener(_Stay, urllib.request.HTTPSHandler(context=_certificates()))

    def _wait(self, number: int, asked: object) -> bool:
        """Before one more try. False: there is no time or no try left."""
        if number >= TRIES - 1:
            return False
        seconds = PAUSES[number]
        try:
            seconds = max(seconds, min(float(asked), LONGEST_PAUSE))
        except (TypeError, ValueError):
            pass
        if self.until is not None and time.monotonic() + seconds > self.until:
            return False
        self.pause(seconds)
        return True

    def ask(self, method: str, path: str, body: dict | None = None, name: str = "", costs: bool = False) -> dict:
        """`costs`: whether credits are taken for this. If the answer to it is lost, it is not asked for again by itself,
        because it may be paid already."""
        request = urllib.request.Request(
            self.url + path, method=method, data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json", "User-Agent": "pass-agent"},
        )
        for number in range(TRIES):
            wait = None
            try:
                with self.opener.open(request, timeout=75) as answer:
                    status, text = answer.status, answer.read(MAX_BODY + 1)
            except urllib.error.HTTPError as exc:
                status, wait = exc.code, exc.headers.get("Retry-After")
                try:
                    text = exc.read(100_000)
                except (OSError, http.client.HTTPException):
                    text = b""
            except (OSError, http.client.HTTPException) as exc:
                cause = getattr(exc, "reason", exc)
                never_sent = isinstance(cause, (ConnectionRefusedError, socket.gaierror, ssl.SSLCertVerificationError))
                if (costs and not never_sent) or not self._wait(number, None):
                    raise Trouble("olostep_down", unsure=costs and not never_sent) from None
                continue
            if self.keep and name:
                self.keep(self.prefix + name, text)
            try:
                found = json.loads(text) if len(text) <= MAX_BODY else None
            except (ValueError, RecursionError):
                found = None
            if 200 <= status < 300:
                if isinstance(found, dict):
                    return found
                raise Trouble("olostep_form", unsure=costs)
            found = found if isinstance(found, dict) else {}
            reason = _why(status, found)
            # Something between us and Olostep may have given up while the batch was already being made.
            unsure = costs and status >= 500
            wait = wait or found.get("retry_after")
            if unsure or reason not in ("olostep_limit", "olostep_down") or not self._wait(number, wait):
                raise Trouble(reason, unsure, _credits(found))
        raise Trouble("olostep_down")

    def follow(self, link: str) -> str | None:
        """Google hides some addresses behind a link of its own, google.com/goto. Asked for it, it says where that leads.

        The link comes from somebody else's answer. So nothing of it is used but the one value, only www.google.com is asked,
        without the key, and only the header Location is read. Nobody goes to where it leads. If Google does not answer
        three times, or there are too many of them, the rest stays hidden.
        """
        name = (parse_qs(urlsplit(link).query).get("url") or [""])[0]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,1500}={0,2}", name):
            return None
        with self.links:
            enough = len(self.ways) >= MAX_LINKS or self.links_time >= LINKS_TIME or list(self.ways.values())[-3:] == [None] * 3
            if name in self.ways or enough:
                return self.ways.get(name)
            place, began = None, time.monotonic()
            home = "https://www.google.com" if self.real else self.url
            request = urllib.request.Request(f"{home}/goto?url={quote(name, safe='')}", headers={"User-Agent": "Mozilla/5.0"})
            try:
                self.opener.open(request, timeout=LINK_WAIT).close()
            except urllib.error.HTTPError as exc:
                place = address(exc.headers.get("Location")) if 300 <= exc.code < 400 else None
                exc.close()
            except (OSError, ValueError, http.client.HTTPException):
                pass
            self.links_time += time.monotonic() - began
            # Its page for robots or for cookies is not where the link leads.
            self.ways[name] = None if place and re.match(r"https?://(?:www|consent)\.google\.[a-z.]+/", place) else place
            return self.ways[name]

    def check(self, needed: int) -> None:
        """Before anything is paid: does the key work, and is there enough? If Olostep does not say, go on."""
        try:
            found = self.ask("GET", "/user/credits/info")
        except Trouble as exc:
            if exc.reason in FOR_ALL:
                raise
            return
        left, more = found.get("credits"), found.get("allow_usage")
        if more is False or (isinstance(left, int) and left < needed):
            raise Trouble("olostep_credits")


# --- What strangers have written ----------------------------------------------------------


def blank(text: str) -> str:
    """The same text without anything that looks like a key."""
    if "T3BlbkFJ" in text:  # in the middle of an old key of OpenAI. Word by word: a pattern for it takes hours on a bad text
        text = re.sub(r"[\w-]+", lambda m: "…" if "T3BlbkFJ" in m[0] else m[0], text)
    return SECRET.sub("…", text)


def said(text: object, most: int, lines: bool = False) -> str:
    """What a stranger has written."""
    return blank(clean(text, most, lines))


def clean(text: object, most: int, lines: bool = False) -> str:
    if not isinstance(text, str):
        return ""
    text = HIDDEN.sub("", text[: most * 4]).encode("utf-8", "replace").decode()
    text = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip() if lines else " ".join(text.split())
    return text[:most].rstrip()


def _ascii(name: str) -> str:
    try:
        return name.encode("idna").decode()
    except UnicodeError:
        return name


def host_of(url: str) -> str:
    try:
        name = (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return ""
    return _ascii(name[4:] if name.startswith("www.") else name)


def is_hidden(url: object) -> bool:
    return isinstance(url, str) and bool(re.match(r"(?:https?://(?:www\.)?google\.com)?/goto\?", url.strip(), re.I))


def address(url: object) -> str | None:
    """A page of the public web, or None."""
    if not isinstance(url, str) or len(url) > 4 * MAX_ADDRESS or is_hidden(url):
        return None
    url = url.strip()
    try:
        parts = urlsplit(url)
        if host_of(url) == "google.com" and parts.path == "/url":  # Google's own way out to a page
            asked = parse_qs(parts.query)
            url = (asked.get("q") or asked.get("url") or [""])[0]
            parts = urlsplit(url)
    except ValueError:
        return None
    url = url.partition("#")[0]
    url = re.sub(r"[?&]utm_source=(?:chatgpt|openai)(?:\.com)?$", "", url)
    good = parts.scheme.lower() in ("http", "https") and "@" not in parts.netloc and re.search(r"\.(?!\d+$)[^.:]+$", host_of(url))
    return url if good and len(url) <= MAX_ADDRESS and not re.search(r"[\s\\<>\"]", url) and not any(bad.search(url) for bad in (HIDDEN, JOINER)) and blank(url) == url else None


def is_own(url: str, site: str) -> bool:
    """The site itself or a part of it, such as blog.example.com. A name that only looks like it is another site."""
    host = host_of(url)
    return bool(site) and (host == site or host.endswith("." + site))


def _list(value: object) -> list[dict]:
    return [one for one in value[:200] if isinstance(one, dict)] if isinstance(value, list) else []


def _content(answer: dict) -> dict:
    """The parsed page. Olostep sends it as JSON inside of JSON."""
    found = answer.get("json_content")
    if isinstance(found, str):
        try:
            found = json.loads(found)
        except (ValueError, RecursionError):
            found = None
    if not isinstance(found, dict):
        raise Trouble("olostep_form")
    return found


def uncover(api: Olostep, page: dict) -> dict:
    """The same page with the real addresses, as far as Google tells them."""
    for part, name in (("organic", "link"), ("sources", "url"), ("inline_references", "url")):
        for one in _list(page.get(part))[:MAX_SOURCES]:
            if is_hidden(one.get(name)):
                one[name] = api.follow(one[name]) or one[name]
    return page


def _is_ad(one: dict) -> bool:
    paid = any(one.get(key) is True for key in ("ad", "is_ad", "sponsored")) or str(one.get("type")).lower() in ("ad", "ads", "sponsored")
    return paid or bool(AD.match(str(one.get("link"))))


def read_google(page: dict, site: str) -> dict:
    """Where the site stands, and who stands above it. `looked`: among how many. Google may have more of them.
    `hidden`: how many more there were whose address Google did not tell. One of them could be the site.
    An ad has no place. Olostep gives them apart, and if one is among the results after all, the others are counted anew."""
    whole = _list(page.get("organic"))
    organic = [one for one in whole if not _is_ad(one)]
    found, hidden = [], sum(is_hidden(one.get("link")) for one in organic)
    for number, one in enumerate(organic, 1):
        if url := address(one.get("link")):
            at = one.get("position")
            place = at if len(organic) == len(whole) and isinstance(at, int) and not isinstance(at, bool) and 0 < at <= 100 else number
            title, snippet = said(one.get("title"), MAX_TITLE), said(one.get("snippet"), MAX_SNIPPET)
            found.append({"position": place, "url": url, "title": title, "snippet": snippet})
    if not found and not hidden and not isinstance(page.get("searchParameters"), dict):
        raise Trouble("olostep_form")
    found.sort(key=lambda one: one["position"])
    ours = next((one for one in found if is_own(one["url"], site)), None)
    above = [host_of(one["url"]) for one in found if ours is None or one["position"] < ours["position"]]
    return {
        "state": "found" if found or hidden else "nothing", "looked": len(found), "hidden": hidden,
        "site": ours and {"position": ours["position"], "url": ours["url"]},
        "above": list(dict.fromkeys(above))[:MAX_RESULTS], "results": found[:MAX_RESULTS],
    }


def _sources(engine: str, page: dict, text: str) -> list[dict]:
    """Every page once. `cited`: the answer itself points to it. Otherwise it was only looked at."""
    named = [(one, engine == "overview" or one.get("cited") is True) for one in _list(page.get("sources"))]
    named += [(one, True) for one in _list(page.get("inline_references"))]
    # A link that the answer makes of a word. An address that only stands there makes the site named and not cited.
    named += [({"url": m[0].rstrip(".,;:!?*_")}, True) for m in list(LINK.finditer(text))[:200] if text[: m.start()].endswith("](")]
    found: dict[str, dict] = {}
    for one, cited in named:
        if url := address(one.get("url")):
            known = found.setdefault(url.rstrip("/"), {"url": url, "title": "", "cited": False})
            known["cited"] = known["cited"] or cited
            known["title"] = known["title"] or said(one.get("title") or one.get("text"), MAX_TITLE)
    return list(found.values())


def _is_written(text: str, site: str) -> bool:
    names = {site}
    try:
        names.add(site.encode().decode("idna"))
    except UnicodeError:
        pass
    # Neither notcafe.example nor cafe.example.org.
    return any(re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-]|\.\w)", text, re.I) for name in names if name)


def has_address(text: str, site: str) -> bool:
    """If the text has the address of the site or of a part of it. Pass asks the same about the question, app/geo/answers.py."""
    return _is_written(LINK.sub(" ", text), site) or any(is_own(url, site) for url in LINK.findall(text))


def plain(name: str) -> str:
    """As names are compared: `Café-Lumo` is `cafe lumo`. The end of a line stays, so no name is put together over it."""
    text = MARKS.sub("", unicodedata.normalize("NFD", name.casefold())).translate(ALIKE)
    return re.sub(r"[^\S\n]+", " ", HYPHEN.sub(" ", text)).strip()


def names_in(text: str, names: list[str], cut: bool = False) -> list[str]:
    """Which of these names the text has, in whole words. Pass goes by the same rule, app/geo/answers.py. An address is no
    name: not the one of a link, and neither lumo.example nor hi@lumo. `cut`: the text goes on, so its last word may not be whole."""
    text = LINK.sub(" ", " ".join(text.rsplit(None, 1)[:-1]) if cut else text)
    # Word by word: one pattern for a whole address takes minutes on a long text without spaces.
    text = plain(re.sub(r"\S+", lambda word: " " if PAGE.search(word[0]) else word[0], text))
    return [name for name in names if (said := plain(name)) and re.search(rf"(?<![\w@]){re.escape(said)}(?![\w@]|\.\w)", text)]


def read_answer(engine: str, page: dict, site: str, names: list[str]) -> dict:
    """`site`: cited, named (its address is in the text) or absent. The rest of what is said about it are hints only:
    `in_sources`: it was looked at and not cited. `similar`: a name like the site's is there, and may be somebody else's.
    `names`: which of the names the whole text has. What that means, Pass decides: the owner may have confirmed them.
    `hidden`: how many sources Google did not tell the address of. One of them could be the site."""
    blocks = "\n\n".join(str(one.get("snippet") or "") for one in _list(page.get("text_blocks")))
    texts = (said(MARK.sub("", t), 50_000, lines=True) for t in (page.get("answer_markdown"), blocks) if isinstance(t, str))
    whole = next((t for t in texts if t), "")
    if not whole:
        # Only if Olostep says so. An answer that is empty without a word is a failure: nobody knows what was there.
        if engine == "overview" and NO_OVERVIEW.search(str(page.get("message"))):
            return {"state": "not_shown"}
        raise Trouble("olostep_form")
    sources = _sources(engine, page, whole)
    own = [one for one in sources if is_own(one["url"], site)]
    status = "cited" if any(one["cited"] for one in own) else "named" if has_address(whole, site) else "absent"
    hidden = [one for one in _list(page.get("sources")) if is_hidden(one.get("url"))]
    signs = " · ".join(f"{clean(one.get('title'), MAX_TITLE)} · {clean(one.get('source'), MAX_TITLE)}" for one in hidden)
    found = names_in(whole, names)
    similar = status == "absent" and bool(found or names_in(signs, names) or _is_written(signs, site))
    ranked = sorted(sources, key=lambda one: (one not in own, not one["cited"]))[:MAX_SOURCES]
    searched = page.get("web_searched")
    return {
        "state": "answered", "site": status, "in_sources": bool(own), "similar": similar, "names": found,
        "searched": searched if isinstance(searched, bool) else None,
        "text": whole[:MAX_ANSWER], "cut": len(whole) > MAX_ANSWER,
        "sources": [one for one in sources if one in ranked], "more_sources": len(sources) - len(ranked), "hidden": len(hidden),
    }


# --- What is asked ------------------------------------------------------------------------


class Task:
    """The questions, and for whom they are asked. All of it is checked here, whoever has written it."""

    def __init__(self, asked: object, settings: object, site: str) -> None:
        asked, settings = asked if isinstance(asked, dict) else {}, settings if isinstance(settings, dict) else {}
        self.country, self.language = str(settings.get("country")), str(settings.get("language"))
        if not re.fullmatch("[A-Z]{2}", self.country) or not re.fullmatch("[a-z]{2}", self.language):
            raise Trouble("olostep_request")
        self.site = host_of(site if "://" in site else "https://" + site)
        self.names = [n for n in (clean(n, MAX_NAME) for n in (asked.get("names") or [])[:MAX_NAMES]) if len(n) > 2]
        self.questions, seen = [], set()
        for one in _list(asked.get("questions"))[:MAX_QUESTIONS]:
            text, query, name = clean(one.get("text"), MAX_TEXT), clean(one.get("query"), MAX_QUERY), str(one.get("id"))
            if text and query and text.lower() not in seen and ID.fullmatch(name) and name not in seen:
                seen |= {text.lower(), name}
                self.questions.append({"id": name, "text": text, "query": " ".join(query.split()[:MAX_WORDS])})
        if not self.questions or not self.site:
            raise Trouble("olostep_request")
        known = settings.get("known")
        self.known = known if isinstance(known, dict) else {}
        self.engines = [e for e in ENGINES if e in (settings.get("engines") or ENGINES)]

    def head(self) -> dict:
        return {"version": 1, "country": self.country, "language": self.language, "site": self.site}

    def url(self, pattern: str, text: str) -> str:
        gl, hl = GL.get(self.country, self.country.lower()), HL.get(self.language, self.language)
        return pattern.format(q=quote(text, safe=""), gl=gl, hl=hl)

    def is_same(self, file: dict) -> bool:
        return all(file.get(key) == value for key, value in self.head().items())


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class File:
    """What is known so far. It is there after every step, whole, also if the next one never comes to its end."""

    def __init__(self, path: Path, key: str) -> None:
        self.path, self.key, self.lock = path, key, threading.Lock()

    def read(self) -> dict:
        try:
            found = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return {}
        return found if isinstance(found, dict) else {}

    def write(self, data: dict) -> None:
        with self.lock:
            text = json.dumps(data, ensure_ascii=False, indent=1)
            if self.key and self.key in text:
                raise Trouble("secret_found")
            new = self.path.with_name(self.path.name + ".new")
            new.write_text(text + "\n", encoding="utf-8")
            os.replace(new, self.path)


# --- Batches ------------------------------------------------------------------------------


def _batch(state: str, why: str | None = None, batch: str | None = None, asked_at: str | None = None) -> dict:
    return {"state": state, "why": why, "batch": batch, "asked_at": asked_at, "credits": None, "seconds": None}


def _known(task: Task, name: str) -> dict | None:
    """A batch that an earlier run has made, as Pass has kept it."""
    batches = task.known.get("batches")
    one = batches.get(name) if isinstance(batches, dict) else None
    if not isinstance(one, dict) or not ID.fullmatch(str(one.get("batch") or "")):
        return None
    return _batch("sent", batch=one["batch"], asked_at=clean(one.get("asked_at"), 40) or None)


def _is_open(batch: dict | None) -> bool:
    return bool(batch) and batch["state"] in ("sent", "waiting")


def _serves(api: Olostep, parser: str, country: str) -> bool:
    """Not everything can be asked from every country. If Olostep does not say, try it."""
    try:
        listed = api.ask("GET", f"/v1/countries?service=batches&parser={parser}").get("countries")
    except Trouble as exc:
        if exc.reason in FOR_ALL:
            raise
        return True
    return not isinstance(listed, list) or not listed or country in listed


def _order(api: Olostep, name: str, parser: str, country: str | None, items: list[dict]) -> str:
    body = {"parser": {"id": parser}, "items": items, "webhook": False} | ({"country": country} if country else {})
    batch = str(api.ask("POST", "/v1/batches", body, name=f"{name}-batch", costs=True).get("id") or "")
    if not ID.fullmatch(batch):
        raise Trouble("olostep_form", unsure=True)
    return batch


def _look(api: Olostep, name: str, one: dict) -> str:
    """How far the batch is: waiting, failed or completed. With what it has cost and how long it took, once that is known."""
    info = api.ask("GET", f"/v1/batches/{one['batch']}", name=f"{name}-info")
    if info.get("status") not in ("completed", "failed"):
        one.update(state="waiting", why=None)
        return "waiting"
    began, ended = info.get("created"), info.get("completed_at")
    if isinstance(began, int) and isinstance(ended, int) and 0 <= ended - began < 100_000:
        one["seconds"] = ended - began
    one["credits"] = _credits(info)
    if info["status"] == "failed":
        one.update(state="failed", why="olostep_failed")
    return info["status"]


def _items(api: Olostep, name: str, batch: str, status: str) -> dict[str, str]:
    found = api.ask("GET", f"/v1/batches/{batch}/items?status={status}&limit=100", name=f"{name}-items-{status}")
    if not isinstance(found.get("items"), list):
        raise Trouble("olostep_form")
    return {str(one.get("custom_id")): str(one.get("retrieve_id") or "") for one in _list(found["items"])}


# --- Google -------------------------------------------------------------------------------

WAYS = ("batch", "near")


def _name(query: str) -> str:
    """The same for the same search, also in another run."""
    return "g" + hashlib.sha256(query.encode()).hexdigest()[:16]


def _searched(task: Task, before: dict) -> tuple[dict[str, dict], list[str], dict[str, dict | None]]:
    """What an earlier try has left: by search, the searches that have no result yet, and the batches."""
    same = task.is_same(before)
    done = {str(one.get("query")): one for one in _list(before.get("searches"))} if same else {}
    left = [q for q in dict.fromkeys(q["query"] for q in task.questions) if done.get(q, {}).get("state") not in ("found", "nothing")]
    return done, left, {way: before.get(way) if same and isinstance(before.get(way), dict) else None for way in WAYS}


def google(api: Olostep, task: Task, file: File) -> str | None:
    """One search for every question, all together. Returns why there is nothing, or not all of it, that could be had.

    `batch`: from the customers' country. What Olostep does not find there it is asked for once more, `near`: from anywhere,
    and only the address says for which country and language it is. So that is not quite what the customers see.
    """
    done, left, batches = _searched(task, file.read())
    for one in _list(task.known.get("google")):  # paid for in an earlier run
        done.setdefault(str(one.get("query")), {"retrieve_id": one.get("retrieve_id"), "way": one.get("way")})
    if not any(batches.values()):
        batches.update({way: _known(task, name) for way, name in zip(WAYS, ("google", "google-near"))})
    queries = list(dict.fromkeys(q["query"] for q in task.questions))
    got = {q: {k: v for k, v in done[q].items() if k not in ("id", "query")} for q in queries if q not in left}
    stop: list[str] = []
    until = api.until if api.until is not None else time.monotonic() + GOOGLE_TIME
    saving = threading.Lock()

    def save() -> None:
        with saving:
            searches = [{"id": q["id"], "query": q["query"], **got[q["query"]]} for q in task.questions if q["query"] in got]
            data = {**task.head(), "made_at": now(), **batches, "searches": searches}
            for chars in (150, 0):  # the file has a limit, and the snippets matter least
                if len(json.dumps(data, ensure_ascii=False, indent=1).encode()) <= MAX_FILE:
                    break
                some = [{**one, "results": [{**r, "snippet": r["snippet"][:chars]} for r in one.get("results", [])]} for one in searches]
                data["searches"] = [new if one.get("results") else one for new, one in zip(some, searches)]
            file.write(data)

    def fail(some: list[str], way: str, exc: Trouble, name: str | None = None) -> None:
        for query in some:
            got[query] = {"state": "failed", "why": "olostep_unsure" if exc.unsure else exc.reason, "way": way, "retrieve_id": name}
        if exc.reason in FOR_ALL and not stop:
            stop.append(exc.reason)
        save()

    def fetch(query: str) -> None:
        name, way = done[query]["retrieve_id"], done[query].get("way")
        way = way if way in WAYS else "batch"
        try:
            answer = api.ask("GET", f"/v1/retrieve?retrieve_id={name}&formats=json", name=f"google-{queries.index(query) + 1}-{way}")
            found = read_google(uncover(api, _content(answer)), task.site)
        except Trouble as exc:
            fail([query], way, exc, name)
        else:
            got[query] = {"why": None, "way": way, "retrieve_id": name, **found}
            save()

    def each(some: list[str]) -> None:
        with ThreadPoolExecutor(AT_ONCE) as pool:
            list(pool.map(fetch, some))

    def together(some: list[str], way: str) -> list[str]:
        """Returns the searches that Olostep did not make in this way."""
        raw, country = {"batch": ("google", task.country), "near": ("google-near", None)}[way]
        if not _is_open(batches[way]):
            if country and not _serves(api, GOOGLE, country):
                return some
            # First that it is on its way, as with the assistants.
            batches[way] = _batch("unsure", "olostep_unsure", asked_at=now())
            save()
            try:
                items = [{"custom_id": _name(q), "url": task.url(SEARCH, q)} for q in some]
                name = _order(api, raw, GOOGLE, country, items)
            except Trouble as exc:
                if not exc.unsure:
                    batches[way] = {**_batch("failed", exc.reason), "credits": exc.credits}
                    if exc.reason in ("olostep_refused", "olostep_country"):
                        save()
                        return some
                fail(some, way, exc)
                return []
            batches[way] = _batch("sent", batch=name, asked_at=batches[way]["asked_at"])
            save()
        batch = batches[way]
        while True:
            try:
                state = _look(api, raw, batch)
                if state == "failed":
                    return some
                if state == "completed":
                    ready = _items(api, raw, batch["batch"], "completed")
                    batch.update(state="ready", why=None)
                    break
            except Trouble as exc:
                gone = exc.reason == "olostep_gone"
                batch.update(state="gone" if gone else "waiting", why=exc.reason)
                if gone or exc.reason == "olostep_key":
                    fail(some, way, exc)
                    return []
            save()
            if time.monotonic() + api.every > until:
                fail(some, way, Trouble("olostep_slow"))  # the batch stays in the file, and a repeated job goes on with it
                return []
            api.pause(api.every)
        there = [q for q in some if ID.fullmatch(ready.get(_name(q), ""))]
        done.update({q: {"retrieve_id": ready[_name(q)], "way": way} for q in there})
        each(there)
        return [q for q in some if q not in there]

    kept = [q for q in left if ID.fullmatch(str(done.get(q, {}).get("retrieve_id") or ""))]
    new = [q for q in left if q not in kept]
    if new and not any(_is_open(one) for one in batches.values()):
        api.check(GOOGLE_CREDITS * len(new))
    each(kept)
    for way in WAYS[_is_open(batches["near"]) :]:
        if new and not stop:
            new = together(new, way)
    if new and not stop:
        fail(new, "near", Trouble("olostep_failed"))
    save()
    states = [one["state"] for one in got.values()]
    print(f"Searches: {len(states)} · failed: {states.count('failed')} · credits: {_sum(_google_credits(file.read()))}")
    if stop:
        return stop[0]
    return None if any(one != "failed" for one in states) else next(one["why"] for one in got.values())


def _google_credits(data: dict) -> list:
    return [data[way].get("credits") for way in WAYS if isinstance(data.get(way), dict)]


def _said(credits: float | None) -> str:
    """A failed request should cost nothing, but only Olostep knows whether it did."""
    return "unknown" if credits is None else str(credits) if credits else "not charged"


def _sum(credits: list) -> str:
    known, more = [c for c in credits if c is not None], sum(c is None for c in credits)
    return " + ".join([str(sum(known))] * bool(known) + [f"unknown for {more}"] * bool(more)) or "0"


# --- The assistants -----------------------------------------------------------------------


def _begin(task: Task, file: File) -> dict:
    """The file as an earlier try has left it, or a new one with the batches that Pass knows of."""
    before = file.read()
    if task.is_same(before) and before.get("questions") == [{"id": q["id"], "text": q["text"]} for q in task.questions]:
        return before
    engines = {}
    for name in task.engines:
        if one := _known(task, name):
            engines[name] = {**one, "answers": []}
    return {**task.head(), "questions": [{"id": q["id"], "text": q["text"]} for q in task.questions], "engines": engines}


def _engine(*args, **kwargs) -> dict:
    return {**_batch(*args, **kwargs), "answers": []}


def _states(engines: dict) -> str:
    states = ", ".join(f"{name} {one['state']}" for name, one in engines.items())
    return f"{states or 'none'} · credits: {_sum([one['credits'] for one in engines.values() if not _is_open(one)])}"


def _missing(task: Task, data: dict) -> list[str]:
    """The assistants that have to be asked. Not those with a batch, and not those that may have one."""
    engines = data["engines"]
    return [e for e in task.engines if e not in engines or (engines[e]["state"] == "failed" and not engines[e]["batch"])]


def send(api: Olostep, task: Task, file: File) -> str | None:
    """Hand the questions over, one batch for each assistant.

    A batch that is there already is not made again, and neither is one of which nobody knows whether it was made.
    """
    data = _begin(task, file)
    engines = data["engines"]
    missing = _missing(task, data)
    trouble = None
    try:
        if missing:
            api.check(ANSWER_CREDITS * len(task.questions) * len(missing))
        for name in missing:
            if not _serves(api, ENGINES[name][0], task.country):
                engines[name] = _engine("failed", "olostep_country")
                file.write(data)
                continue
            parser, pattern = ENGINES[name]
            items = [{"custom_id": q["id"], "url": task.url(pattern, q["text"])} for q in task.questions]
            # First that it is on its way: if this machine is stopped now, nobody makes it a second time.
            engines[name] = _engine("unsure", "olostep_unsure", asked_at=now())
            file.write(data)
            try:
                batch = _order(api, name, parser, task.country, items)
                engines[name] = _engine("sent", batch=batch, asked_at=engines[name]["asked_at"])
            except Trouble as exc:
                if not exc.unsure:
                    engines[name] = {**_engine("failed", exc.reason), "credits": exc.credits}
                trouble = trouble or ("olostep_unsure" if exc.unsure else exc.reason)
                if exc.reason in FOR_ALL:
                    raise
            finally:
                file.write(data)
    except Trouble as exc:
        trouble = exc.reason
        for name in missing:
            if name not in engines:
                engines[name] = _engine("failed", trouble)
        file.write(data)
    print(f"Batches: {_states(engines)}")
    return trouble


def _collect(api: Olostep, task: Task, name: str, engine: dict) -> None:
    if _look(api, name, engine) != "completed":
        return
    batch = engine["batch"]
    done, failed = _items(api, name, batch, "completed"), _items(api, name, batch, "failed")
    # What was read in an earlier try and broke off after that is not asked for again.
    answers = {a["id"]: a for a in engine["answers"]}
    for q in task.questions:
        if q["id"] in answers:
            continue
        found = done.get(q["id"], "")
        result: dict = {"state": "failed", "why": "olostep_failed" if q["id"] in failed or not found else "olostep_form"}
        if ID.fullmatch(found):
            try:
                answer = api.ask("GET", f"/v1/retrieve?retrieve_id={found}&formats=json", name=f"{name}-{q['id']}")
                result = read_answer(name, uncover(api, _content(answer)), task.site, task.names)
            except Trouble as exc:
                if exc.reason not in ("olostep_gone", "olostep_form", "olostep_refused"):
                    raise  # it is still there, so it can be fetched another time
                result = {"state": "gone" if exc.reason == "olostep_gone" else "failed", "why": exc.reason}
        engine["answers"].append({"id": q["id"], "text_asked": q["text"], **result})
    states = {a["state"] for a in engine["answers"]}
    # Olostep keeps answers for a while only. Pass says so and does not order them again by itself.
    engine.update(state="gone" if states == {"gone"} else "ready", why="olostep_gone" if states == {"gone"} else None)


def _fit(data: dict) -> dict:
    """The file has a limit. Long answers get shorter, and the marks on them stay."""
    for chars, sources in ((MAX_ANSWER, MAX_SOURCES), (1000, 12), (500, 8), (200, 5), (100, 2), (0, 0)):
        if len(json.dumps(data, ensure_ascii=False, indent=1).encode()) <= MAX_FILE:
            break
        for engine in data["engines"].values():
            for one in engine["answers"]:
                if one["state"] == "answered":
                    one["cut"], one["text"] = one["cut"] or len(one["text"]) > chars, one["text"][:chars]
                    kept = [s for n, s in enumerate(one["sources"]) if n < sources or is_own(s["url"], data["site"])]
                    one["more_sources"], one["sources"] = one["more_sources"] + len(one["sources"]) - len(kept), kept
    return data


def collect(api: Olostep, task: Task, file: File, tell: bool = True) -> str | None:
    """Look once. What is ready is taken, what is not is `waiting`: that is no failure, and nobody waits here."""
    data, trouble = _begin(task, file), None
    for name, engine in data["engines"].items():
        if not _is_open(engine) or name not in ENGINES:
            continue
        try:
            _collect(api, task, name, engine)
        except Trouble as exc:
            if exc.reason == "olostep_gone":
                engine.update(state="gone", why="olostep_gone")
            else:  # the batch is still there
                engine.update(state="waiting", why=exc.reason)
                trouble = exc.reason
        file.write(_fit(data))
        if trouble in FOR_ALL:
            break
    file.write(_fit(data))
    if tell:
        print(f"Answers: {_states(data['engines'])}")
    return trouble


def ask(api: Olostep, task: Task, file: File) -> str | None:
    """Hand the questions over and wait for a while. What is not ready then is collected by a later run."""
    trouble, end = send(api, task, file), time.monotonic() + api.wait
    api.until = end
    while any(_is_open(one) for one in _begin(task, file)["engines"].values()):
        reason = collect(api, task, file, tell=False)
        if reason == "olostep_key" or time.monotonic() + api.every > end:
            trouble = trouble or reason
            break
        api.pause(api.every)
    engines = _begin(task, file)["engines"]
    print(f"Answers: {_states(engines)}")
    return trouble


def cancel(api: Olostep, task: Task, file: File) -> str | None:
    """Take back what has not begun yet. What is running goes on, and is paid for if it succeeds."""
    data, trouble = _begin(task, file), None
    for name, engine in data["engines"].items():
        if not _is_open(engine):
            continue
        try:
            found = api.ask("POST", f"/v1/batches/{engine['batch']}/cancel", {}, name=f"{name}-cancel")
            some = [found.get(key) for key in ("canceled_count", "in_flight_count", "done_count")]
            back, going, done = [n if isinstance(n, int) else None for n in some]
            engine.update(state="stopped", why=None, canceled=back, running=going, done=done)
        except Trouble as exc:
            engine.update(state="stopped", why=exc.reason, canceled=None, running=None, done=None)
            trouble = trouble or exc.reason
        file.write(data)
    return trouble


# --- On your own computer -----------------------------------------------------------------

# People who type this want to go there and ask nothing, so Google should have no overview for it.
PROBE = {"id": "q1", "text": "youtube", "query": "youtube"}
NAMES = {"overview": "Google AI Overview", "aimode": "Google AI Mode", "chatgpt": "ChatGPT"}
SAYS = {
    "no_olostep_key": "OLOSTEP_API_KEY is empty", "olostep_key": "Olostep does not accept this key",
    "olostep_credits": "there are not enough credits", "olostep_limit": "Olostep asks to slow down. Try again later",
    "olostep_down": "Olostep did not answer. Try again later", "olostep_refused": "Olostep refused the request: see raw/",
    "olostep_unsure": "the connection broke while it was being asked for, so it may be paid for already",
    "olostep_country": "Olostep does not serve this country", "olostep_form": "the answer has another form than expected: see raw/",
    "olostep_slow": "it is not ready yet. Run the same command later: it goes on and does not pay again",
}  # fmt: skip


class Trial:
    """One or two questions, for real. The question without an overview has a file of its own, and so a batch of its own."""

    def __init__(self, known: dict, folder: Path, key: str) -> None:
        self.folder, self.task = folder, Task(known["asked"], known["settings"], known["site"])
        self.probe = Task({"questions": [PROBE]}, {**known["settings"], "engines": ["overview"]}, known["site"])
        self.found = File(folder / "google.json", key)
        self.parts = [("", self.task, File(folder / "answers.json", key)), ("probe-", self.probe, File(folder / "probe.json", key))]

    def left(self) -> tuple[list[str], list[tuple[str, list[str]]]]:
        """What has to be paid for: searches, and questions with the assistants that get them."""
        done, some, batches = _searched(self.task, self.found.read())
        under_way = any(_is_open(one) for one in batches.values())
        searches = [] if under_way else [q for q in some if not done.get(q, {}).get("retrieve_id")]
        asks = [(q["text"], _missing(task, _begin(task, file))) for _, task, file in self.parts for q in task.questions]
        return searches, [(text, engines) for text, engines in asks if engines]


def _agree(trial: Trial) -> int | None:
    """How many credits it may take, or None without a yes. Nobody is asked when nothing is paid."""
    searches, asks = trial.left()
    google, answers = GOOGLE_CREDITS * len(searches), ANSWER_CREDITS * sum(len(engines) for _, engines in asks)
    if not google + answers:
        return 0
    print(f"\nSite: {trial.task.site} · country: {trial.task.country} · language: {trial.task.language}\n")
    for query in searches:
        print(f"  Google search: {query}")
    for text, engines in asks:
        why = " (to see what comes when there is no overview)" if text == PROBE["text"] else ""
        print(f"  {', '.join(NAMES[e] for e in engines)}: {text}{why}")
    print(
        f"\nAt most {google + answers} credits: {google} for Google and {answers} for the answers. What is here already is not "
        f"ordered again.\nEverything goes into {trial.folder}\n"
    )
    try:
        return google + answers if input("Send it? Type yes: ").strip().lower() == "yes" else None
    except EOFError:
        return None


def _show_google(data: dict) -> None:
    for one in _list(data.get("searches")):
        if one["state"] == "failed":
            said = f"failed: {one['why']}"
        else:
            place = f"place {one['site']['position']}" if one["site"] else f"not among the {one['looked']} that could be read"
            said = f"{place}, above: {', '.join(one['above']) or 'nobody'}"
            said += f", {one['hidden']} more without an address" if one.get("hidden") else ""
            said += ", approximate: not from this country" if one["way"] == "near" else ""
        print(f"  Google · {one['query']}: {said}")
    for batch in (data[way] for way in WAYS if isinstance(data.get(way), dict)):
        print(f"  Google, all of them: {batch['state']} {batch['why'] or ''} · credits: {_said(batch['credits'])} · seconds: {batch['seconds'] or 'unknown'}")


def _show_engine(name: str, engine: dict, site: str) -> None:
    print(f"  {NAMES.get(name, name)}: {engine['state']} {engine['why'] or ''} · credits: {_said(engine['credits'])} · seconds: {engine.get('seconds') or 'unknown'}")
    for a in engine["answers"]:
        more = ""
        if a["state"] == "answered":
            ours = next((one["url"] for one in a["sources"] if one["cited"] and is_own(one["url"], site)), None)
            more = f" · {ours}" * bool(ours) + f" · {len(a['sources'])} sources" + f", {a.get('hidden')} hidden" * bool(a.get("hidden"))
        print(f"    {a['text_asked']}: {a['state']} {a.get('site') or a.get('why') or ''}{more}")


def attempt(args: argparse.Namespace, key: str) -> int:
    """It can be left at any time: the same command goes on, and what has come is not paid for twice."""
    os.umask(0o077)
    folder = Path(args.folder).expanduser().resolve()
    (folder / "raw").mkdir(parents=True, exist_ok=True)

    def keep(name: str, text: bytes) -> None:
        (folder / "raw" / f"{name}.json").write_bytes(text.replace(api.key.encode(), b"***"))

    api = Olostep(key, keep=keep)
    plan = File(folder / "try.json", api.key)
    if known := plan.read():
        if args.ask or args.site:
            print("Here is a test that has begun already, so this goes on with it. For a new one add --folder with another name")
    else:
        if not args.site or not args.ask or len(args.ask) > 2:
            print("For a new test: --site, --country, --language and one or two times --ask \"question\" \"short search\"")
            return 2
        questions = [{"id": f"q{n}", "text": text, "query": query} for n, (text, query) in enumerate(args.ask, 1)]
        known = {"site": args.site, "asked": {"names": args.name or [], "questions": questions}}
        known["settings"] = {"country": args.country.upper(), "language": args.language.lower()}
    trial = Trial(known, folder, api.key)
    needed = _agree(trial)
    if needed is None:
        print("Nothing was sent")
        return 0
    if needed:
        api.check(needed)
    plan.write(known)

    def failed(reason: str | None, what: str = "") -> bool:
        if reason:
            print(what + SAYS.get(reason, reason))
        return reason in FOR_ALL

    end = time.monotonic() + args.minutes * 60
    for api.prefix, task, file in trial.parts:
        if failed(send(api, task, file)):
            return 1
    api.prefix = ""
    print("\nThis may take 6 minutes. You can leave with Ctrl+C: the same command goes on later and does not pay again\n")
    api.until = time.monotonic() + (GOOGLE_TIME if api.real else api.wait)
    if _searched(trial.task, trial.found.read())[1] and failed(google(api, trial.task, trial.found), "Google: "):
        return 1
    api.until = None
    _show_google(trial.found.read())
    shown: set[str] = set()
    while True:
        waiting = False
        for api.prefix, task, file in trial.parts:
            reason = collect(api, task, file, tell=False)
            for name, engine in file.read()["engines"].items():
                if _is_open(engine):
                    waiting = True
                elif api.prefix + name not in shown:  # each as soon as it is there
                    shown.add(api.prefix + name)
                    _show_engine(name, engine, task.site)
            if reason and failed(reason):
                return 1
        if not waiting:
            break
        if time.monotonic() > end:
            print("Not all of them are ready yet. Run the same command later")
            break
        time.sleep(args.every)
    spent = [*_google_credits(trial.found.read()), *(e["credits"] for _, _, file in trial.parts for e in file.read()["engines"].values())]
    print(f"\nCredits for all of it, as Olostep says: {_sum(spent)}\nWhat Olostep has sent is in {folder}/raw")
    return 0


# --- The start ----------------------------------------------------------------------------


def _file(name: str) -> object:
    try:
        path = Path(name)
        return json.loads(path.read_text(encoding="utf-8")) if path.stat().st_size <= MAX_FILE else None
    except (OSError, ValueError, RecursionError):
        return None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="olostep.py", description="The key is read from OLOSTEP_API_KEY and from nowhere else.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("google", "send", "collect", "cancel"):
        one = commands.add_parser(name)
        for option in ("--site", "--questions", "--settings", "--out"):
            one.add_argument(option, required=True)
        one.add_argument("--engine", choices=list(ENGINES), help="only this assistant")
    one = commands.add_parser("try", help="ask one or two questions for real, from your own computer")
    one.add_argument("--site", help="the address of the site")
    one.add_argument("--country", default="US", help="of the customers, such as NL")
    one.add_argument("--language", default="en", help="of the customers, such as nl")
    one.add_argument("--name", action="append", help="what the site calls itself")
    one.add_argument("--ask", nargs=2, action="append", metavar=("QUESTION", "SEARCH"))
    one.add_argument("--folder", default="~/olostep-test")
    one.add_argument("--minutes", type=int, default=40, help="how long to wait for the answers")
    one.add_argument("--every", type=int, default=EVERY, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    key = os.environ.pop("OLOSTEP_API_KEY", "")
    try:
        if args.command == "try":
            return attempt(args, key)
        api = Olostep(key)
        settings = _file(args.settings)
        if args.engine and isinstance(settings, dict):
            settings["engines"] = [args.engine]
        task = Task(_file(args.questions), settings, args.site)
        if args.command == "google":
            api.until = time.monotonic() + (GOOGLE_TIME if api.real else api.wait)
        reason = {"google": google, "send": ask, "collect": collect, "cancel": cancel}[args.command](api, task, File(Path(args.out), api.key))
    except Trouble as exc:
        reason = exc.reason
    except KeyboardInterrupt:
        print("\nStopped. What has come so far is kept")
        return 130
    except Exception as exc:  # its text could have the key in it
        where = exc.__traceback__
        while where and where.tb_next:
            where = where.tb_next
        print(f"{type(exc).__name__} in line {where.tb_lineno if where else 0}")
        reason = "olostep_unknown"
    if reason:
        print(SAYS.get(reason, reason) if args.command == "try" else f"pass-reason: {reason}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
