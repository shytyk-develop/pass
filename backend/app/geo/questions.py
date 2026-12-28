"""The questions of a site: what its customers would ask Google and an AI assistant.

One of them asks for the site by its name (`intent` is `name`). It is always there and comes last, and what is found for it
is counted apart: it says whether the site is known, and the others whether somebody finds it who does not know it.

An agent writes the first ones, and the owner can change them. They are kept with the site, so that every later audit and
every new look at the AI answers asks the same. They belong to one address, one country and one language: for other
customers there are others, and going back finds the old ones again.

With them are the names that the site goes by. An agent suggests them, and only the owner can say that they are theirs:
a confirmed one makes an AI answer count, app/geo/answers.py.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from fastapi import HTTPException

from app.geo.audit_result import checked
from app.geo.olostep import MAX_QUESTIONS, asked
from app.geo.pages import line
from app.models import Site
from app.templates.olostep import MAX_NAME, MAX_NAMES, plain

MAX_SETS = 6  # of other customers, the oldest goes first
MAX_TEXT, MAX_QUERY, MAX_WORDS = 200, 80, 5  # as in questions.schema.json
MIN_LETTERS = 4  # of a name
NAME = "name"
# “Who is …?” fits a person and a firm. This is only for lists that nobody has written such a question for.
WHO_IS = {
    "nl": "Wie is {}?", "de": "Wer ist {}?", "fr": "Qui est {} ?", "es": "¿Quién es {}?", "it": "Chi è {}?", "pt": "Quem é {}?", "pl": "Kim jest {}?",
    "uk": "{}: хто це?", "ru": "{}: кто это?", "cs": "Kdo je {}?", "sk": "Kto je {}?", "da": "Hvem er {}?", "nb": "Hvem er {}?", "sv": "Vem är {}?",
}  # fmt: skip


class Names(NamedTuple):
    given: list[str]
    confirmed: bool  # the owner has said that these are theirs


def _for(site: Site) -> dict[str, Any]:
    return {"url": site.production_url, "country": site.country, "language": site.language}


def _fits(kept: dict[str, Any], who: dict[str, Any]) -> bool:
    return all(kept[key] == who[key] for key in ("url", "country", "language"))


def _kept(site: Site, who: dict[str, Any] | None = None) -> dict[str, Any] | None:
    return next((one for one in site.geo_questions or [] if _fits(one, who or _for(site))), None)


def names_for(site: Site, who: dict[str, Any] | None = None) -> Names:
    """`who`: other customers than those that the site has now, such as the ones of a measurement."""
    kept = _kept(site, who)
    return Names(kept["names"], kept.get("confirmed", False)) if kept else Names([], False)


def by_name(questions: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    return next((q for q in questions if q["intent"] == NAME), None)


def _named(site: Site, names: Sequence[str], questions: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """With the question about the name, if there is room for it. Without a name the site goes by its address."""
    if by_name(questions):
        return list(questions)
    host = (urlsplit(site.production_url or "").hostname or "").removeprefix("www.")
    name = next((n for n in names if asked(n)), host)
    query = " ".join(name.split()[:MAX_WORDS])[:MAX_QUERY]
    text = WHO_IS.get(site.language or "", "Who is {}?").format(name)
    if same := next((q for q in questions if asked(q["text"]) == asked(text) or asked(q["query"]) == asked(query)), None):
        return [q | {"intent": NAME} if q is same else q for q in questions]  # the owner has asked for it already
    if len(questions) >= MAX_QUESTIONS:
        return list(questions)
    return [*questions, {"id": f"q{len(questions) + 1}", "text": text, "query": query, "intent": NAME, "main": True}]


def saved(site: Site) -> dict[str, Any] | None:
    """Those for the customers that the site has now, as the workflow takes them. None: there are none."""
    kept = _kept(site)
    if not kept or not kept["questions"]:
        return None
    return {"version": 1, "names": kept["names"], "questions": _named(site, kept["names"], kept["questions"])}


def keep(site: Site, names: Sequence[str], questions: Sequence[dict[str, Any]], confirmed: bool = False) -> None:
    """Call it with the site locked, before the commit. Names that nobody has confirmed do not replace those of the owner."""
    if not confirmed and names_for(site).confirmed:
        names, confirmed = names_for(site)
    others = [one for one in site.geo_questions or [] if not _fits(one, _for(site))]
    site.geo_questions = [{**_for(site), "names": list(names), "confirmed": confirmed, "questions": list(questions)}, *others][:MAX_SETS]


def _letters(name: str) -> int:
    return sum(letter.isalpha() for letter in plain(name))


def shown_names(site: Site) -> dict[str, Any] | None:
    """For the owner to confirm or to change. A suggestion that is too short to be confirmed is none. None: there are no customers yet."""
    if not all(_for(site).values()):
        return None
    given, confirmed = names_for(site)
    return {"names": given if confirmed else [name for name in given if _letters(name) >= MIN_LETTERS], "confirmed": confirmed}


def confirm(site: Site, given: Sequence[str]) -> None:
    """The owner says: these are ours, and no others. Call it with the site locked, before the commit."""
    if not all(_for(site).values()):
        raise _no_customers()
    names: dict[str, str] = {}
    for name in filter(None, map(line, given)):
        if len(name) > MAX_NAME:
            raise _wrong(f"A name can have up to {MAX_NAME} characters", "bad_names")
        if _letters(name) < MIN_LETTERS:
            message = f"“{name}” is too short: a name needs at least {MIN_LETTERS} letters. Shorter ones turn up in too many answers that are not about you"
            raise _wrong(message, "bad_names")
        names.setdefault(plain(name), name)
    if len(names) > MAX_NAMES:
        raise _wrong(f"At most {MAX_NAMES} names", "bad_names")
    kept = _kept(site)
    keep(site, list(names.values()), kept["questions"] if kept else [], confirmed=True)


def read_questions(found: dict[str, Any]) -> dict[str, Any]:
    """What the agent has written. The form is that of the schema, but each question has an id besides, and the one about
    the name is the last of the list: so the workflow has put it together."""
    questions = found.get("questions")
    bare = [{k: v for k, v in q.items() if k != "id"} if isinstance(q, dict) else q for q in questions] if isinstance(questions, list) else [None]
    named = bare.pop() if bare and isinstance(bare[-1], dict) and bare[-1].get("intent") == NAME else None
    name = {k: v for k, v in named.items() if k not in ("intent", "main")} if named else {"text": "-", "query": "-"}
    checked("questions", {**found, "by_name": name, "questions": bare})
    bare += [{**name, "intent": NAME, "main": True}] if named else []
    return {"version": 1, "names": found["names"], "questions": [{"id": f"q{n}", **q} for n, q in enumerate(bare, 1)]}


def _wrong(message: str, code: str = "bad_questions") -> HTTPException:
    return HTTPException(status_code=422, detail={"code": code, "message": message})


def _no_customers() -> HTTPException:
    message = "Say first who your customers are: that is asked before an audit"
    return HTTPException(status_code=409, detail={"code": "no_customers", "message": message})


def change(site: Site, given: Sequence[dict[str, str]]) -> None:
    """The owner's own list, whole. Call it with the site locked, before the commit."""
    if not all(_for(site).values()):
        raise _no_customers()
    before = saved(site)
    known = {q["id"]: q for q in before["questions"]} if before else {}
    name = next((one for one in given if (known.get(one.get("id") or "") or {}).get("intent") == NAME), None)
    given = [one for one in given if one is not name]
    if len(given) > MAX_QUESTIONS - 1:
        raise _wrong(f"At most {MAX_QUESTIONS - 1} questions, and one more that asks for the site by its name")
    given += [name] if name and given else []  # it does not stand alone
    questions: list[dict[str, Any]] = []
    for number, one in enumerate(given, 1):
        text, query = line(one["text"]), line(one["query"])
        if not asked(text) or len(text) > MAX_TEXT:
            raise _wrong(f"Question {number} needs a text of up to {MAX_TEXT} characters")
        if not asked(query) or len(query) > MAX_QUERY or len(query.split()) > MAX_WORDS:
            raise _wrong(f"Question {number} needs a short search for Google, up to {MAX_WORDS} words")
        for other, q in enumerate(questions, 1):
            if asked(q["text"]) == asked(text) or asked(q["query"]) == asked(query):
                raise _wrong(f"Questions {other} and {number} are the same, or are searched for in the same words")
        old = known.get(one.get("id") or "", {"intent": "need", "main": True})
        questions.append({"id": f"q{number}", "text": text, "query": query, "intent": old["intent"], "main": old["main"]})
    names = names_for(site).given
    keep(site, names, _named(site, names, questions) if questions else [])
