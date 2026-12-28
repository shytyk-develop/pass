"""The questions of a site: what its customers would ask Google and an AI assistant.

One of them asks for the site by its name (`intent` is `name`). It is always there and comes last, and what is found for it
is counted apart: it says whether the site is known, and the others whether somebody finds it who does not know it.

An agent writes the first ones, and the owner can change them. They are kept with the site, so that every later audit and
every new look at the AI answers asks the same. They belong to one address, one country and one language: for other
customers there are others, and going back finds the old ones again.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from fastapi import HTTPException

from app.geo.audit_result import checked
from app.geo.olostep import MAX_QUESTIONS, asked
from app.geo.pages import line
from app.models import Site

MAX_SETS = 6  # of other customers, the oldest goes first
MAX_TEXT, MAX_QUERY, MAX_WORDS = 200, 80, 5  # as in questions.schema.json
NAME = "name"
# “Who is …?” fits a person and a firm. This is only for lists that nobody has written such a question for.
WHO_IS = {
    "nl": "Wie is {}?", "de": "Wer ist {}?", "fr": "Qui est {} ?", "es": "¿Quién es {}?", "it": "Chi è {}?", "pt": "Quem é {}?", "pl": "Kim jest {}?",
    "uk": "{}: хто це?", "ru": "{}: кто это?", "cs": "Kdo je {}?", "sk": "Kto je {}?", "da": "Hvem er {}?", "nb": "Hvem er {}?", "sv": "Vem är {}?",
}  # fmt: skip


def _for(site: Site) -> dict[str, Any]:
    return {"url": site.production_url, "country": site.country, "language": site.language}


def _fits(kept: dict[str, Any], site: Site) -> bool:
    return all(kept[key] == value for key, value in _for(site).items())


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
    kept = next((one for one in site.geo_questions or [] if _fits(one, site)), None)
    if not kept or not kept["questions"]:
        return None
    return {"version": 1, "names": kept["names"], "questions": _named(site, kept["names"], kept["questions"])}


def keep(site: Site, names: Sequence[str], questions: Sequence[dict[str, Any]]) -> None:
    """Call it with the site locked, before the commit."""
    others = [one for one in site.geo_questions or [] if not _fits(one, site)]
    site.geo_questions = [{**_for(site), "names": list(names), "questions": list(questions)}, *others][:MAX_SETS]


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


def _wrong(message: str) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": "bad_questions", "message": message})


def change(site: Site, given: Sequence[dict[str, str]]) -> None:
    """The owner's own list, whole. Call it with the site locked, before the commit."""
    if not (site.production_url and site.country and site.language):
        message = "Say first who your customers are: that is asked before an audit"
        raise HTTPException(status_code=409, detail={"code": "no_customers", "message": message})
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
    names = before["names"] if before else []
    keep(site, names, _named(site, names, questions) if questions else [])
