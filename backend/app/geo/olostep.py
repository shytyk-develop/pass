"""Google and AI assistants, asked through the owner's account at Olostep: whether there is a key, what it costs, and what
came back.

The key is a secret of the site's repository. Pass never sees it. As with the keys of the providers, the owner says that it
is there, and a run that finds it missing or refused takes that back. Who asks is a script in the owner's GitHub Actions
(app/templates/olostep.py). What it brings was written by strangers, so all of it is checked here once more.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.geo.addresses import is_of
from app.geo.addresses import read as read_address
from app.geo.audit_result import WRONG_FILE, Unusable, checked
from app.models import Site, SiteKey

SECRET = "OLOSTEP_API_KEY"
KEY = "olostep"  # in SiteKey.provider
ENGINES = {"overview": "Google AI Overview", "aimode": "Google AI Mode", "chatgpt": "ChatGPT"}
MAX_QUESTIONS = 10
GOOGLE_CREDITS, ANSWER_CREDITS = 1, 3  # for one question: as in the script

# What the script says, in words for a person.
WHY = {
    "no_olostep_key": f"There is no {SECRET} in the repository’s secrets",
    "olostep_key": f"Olostep didn’t accept the key. Put a new one into the secret {SECRET}",
    "olostep_credits": "Your Olostep account doesn’t have enough credits for this",
    "olostep_limit": "Olostep asked to slow down",
    "olostep_down": "Olostep didn’t answer",
    "olostep_refused": "Olostep refused the request",
    "olostep_gone": "Olostep has deleted this answer already. Pass doesn’t order it again by itself",
    "olostep_form": "Olostep sent an answer that Pass can’t read",
    "olostep_slow": "Olostep wasn’t ready in time. What it has begun is kept, and trying again only reads it",
    "olostep_unsure": "The connection broke while this was being asked, so it may be paid for already. Pass doesn’t ask again by itself",
    "olostep_country": "Olostep can’t ask this assistant from your customers’ country",
    "olostep_failed": "Olostep couldn’t get this answer",
    "olostep_request": "The questions were not in the right form",
    "olostep_unknown": "Something went wrong while asking Olostep",
    "secret_found": "The answer contained something that looks like a key or a password, so it didn’t leave GitHub",
    "no_questions": "Claude found nothing on the site that customers would ask about",
}
KEY_PROBLEM = {"no_olostep_key": "missing", "olostep_key": "rejected"}
# How a batch can stand: with these it is still to be read.
OPEN = ("sent", "waiting")


def why(word: str | None) -> str | None:
    return None if word is None else WHY.get(word, WHY["olostep_unknown"])


def audit_price(questions: int) -> int:
    """The most that one audit takes: Google and all assistants for every question."""
    return questions * GOOGLE_CREDITS + answers_price(questions)


def answers_price(questions: int, engines: int = len(ENGINES)) -> int:
    return questions * engines * ANSWER_CREDITS


# --- The key ------------------------------------------------------------------------------


class Key(NamedTuple):
    ready: bool  # the owner has said that it is there
    problem: str | None  # why it is needed again: missing or rejected


async def key(session: AsyncSession, site: Site) -> Key:
    row = await session.get(SiteKey, (site.id, KEY), populate_existing=True)
    return Key(bool(row and row.confirmed_at), row.problem if row else None)


async def require_key(session: AsyncSession, site: Site) -> None:
    if not (await key(session, site)).ready:
        detail = {"code": "no_olostep", "message": f"Add {SECRET} to the repository’s secrets first"}
        raise HTTPException(status_code=409, detail=detail)


async def say_key(session: AsyncSession, site: Site, ready: bool) -> None:
    """The owner says that the secret is saved on GitHub, or that Pass should not use it any more."""
    said = {"confirmed_at": datetime.now(timezone.utc) if ready else None, "problem": None}
    row = insert(SiteKey).values(site_id=site.id, provider=KEY, **said)
    await session.execute(row.on_conflict_do_update(index_elements=[SiteKey.site_id, SiteKey.provider], set_=said))
    await session.commit()


# --- What came back -----------------------------------------------------------------------


def when(said: Any) -> str | None:
    """A time that the script has written down, or None if it is none. Never one that is still to come."""
    try:
        found = datetime.fromisoformat(said)
    except (TypeError, ValueError):
        return None
    found = found if found.tzinfo else found.replace(tzinfo=timezone.utc)
    return min(found, datetime.now(timezone.utc)).isoformat()


def _host(url: str) -> str:
    try:
        host = urlsplit(url).hostname or ""
        return host.encode("idna").decode()
    except (UnicodeError, ValueError):
        return ""


# Below these everybody has a site of their own: id.co.at is not the Indonesian part of co.at.
_SHARED = re.compile(r"(?:ac|co|com|edu|go|gob|gov|gv|mil|ne|net|or|org)\.[a-z]{2}")


def site_of(url: str, country: str) -> str:
    """The site that a page belongs to, without “www.”, a language or this country in front: en.example.com, and
    at.example.com for AT, are example.com. Any other part is a site of its own, such as jobs.example.com."""
    whole = _host(url).rstrip(".").removeprefix("www.")
    site = read_address(f"https://{whole}/").site
    front, _, rest = site.partition(".")
    if front == country.lower() and "." in rest:
        site = rest
    return whole if _SHARED.fullmatch(site) else site


def is_own(url: str, address: str) -> bool:
    """A page of the site or of a part of it, in whatever way a name with accents is written."""
    return is_of(url, read_address(address).site) or is_of(f"https://{_host(url)}/", _host(address).removeprefix("www."))


def _batch(found: dict[str, Any]) -> dict[str, Any]:
    kept = {key: found.get(key) for key in ("state", "why", "batch", "credits", "seconds")}
    return kept | {"asked_at": when(found.get("asked_at"))}


def _same(found: dict[str, Any], country: str, language: str) -> None:
    if (found["country"], found["language"]) != (country, language):
        raise Unusable(WRONG_FILE)


def read_google(found: dict[str, Any], questions: Sequence[dict[str, Any]], address: str, country: str, language: str) -> dict[str, Any]:
    """What Google shows for each question. One that nobody has asked for is left out."""
    checked("google", found)
    _same(found, country, language)
    asked = {q["id"]: q for q in questions}
    searches = []
    for one in found["searches"]:
        question = asked.pop(one["id"], None)
        if question is None or one["query"] != question["query"]:
            continue
        if (place := one.pop("site", None)) and not is_own(place["url"], address):
            place = None
        searches.append({**one, "text": question["text"], "by_name": question.get("intent") == "name", **({} if one["state"] == "failed" else {"place": place})})
    return {
        "made_at": when(found["made_at"]) or datetime.now(timezone.utc).isoformat(), "country": country, "language": language,
        "batches": {way: _batch(found[way]) for way in ("batch", "near") if found[way]}, "searches": searches,
    }  # fmt: skip


def read_answers(found: dict[str, Any], engine: str, questions: Sequence[dict[str, Any]], address: str, country: str, language: str) -> dict[str, Any]:
    """What one assistant has answered, or how far its batch is."""
    checked("answers", found)
    _same(found, country, language)
    if (one := found["engines"].get(engine)) is None:
        raise Unusable(WRONG_FILE)
    asked = {q["id"]: q["text"] for q in questions}
    answers = []
    for answer in one["answers"]:
        if asked.pop(answer["id"], None) != answer.pop("text_asked"):
            continue
        if answer["state"] == "answered":
            cited = any(s["cited"] and is_own(s["url"], address) for s in answer["sources"])
            if answer["site"] == "cited" and not cited:
                answer["site"] = "named"  # no source bears it out
        answers.append(answer)
    counted = {key: one[key] for key in ("canceled", "running", "done") if one.get(key) is not None}
    return {**_batch(one), **counted, "answers": answers}


# --- What it has cost ---------------------------------------------------------------------


def spent(batches: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """By what Olostep itself says. `unknown`: batches that it has said nothing about, and that may have cost something."""
    known, unknown = 0.0, 0
    for one in batches:
        if one.get("credits") is not None:
            known += one["credits"]
        elif one["state"] == "unsure" or (one.get("batch") and one["state"] not in OPEN):
            unknown += 1
    return {"known": int(known) if known == int(known) else round(known, 2), "unknown": unknown}


def known_google(google: dict[str, Any] | None) -> dict[str, Any]:
    """For the script of a new run: what is paid for already, so that it is read instead of ordered."""
    if not google:
        return {}
    names = {"batch": "google", "near": "google-near"}
    batches = {
        names[way]: {"batch": one["batch"], "asked_at": one["asked_at"]}
        for way, one in google["batches"].items() if one["batch"] and one["state"] in OPEN
    }  # fmt: skip
    results = [{key: one[key] for key in ("query", "retrieve_id", "way")} for one in google["searches"] if one["retrieve_id"]]
    return {"known": {"batches": batches, "google": results}}


WORD = re.compile(r"[^\W_]+")


def asked(text: str) -> str:
    """One question, whatever its capital letters, quotes and spaces: `asked` in the workflow."""
    return " ".join(WORD.findall(text.lower()))
