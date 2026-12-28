"""The questions of a site: what its customers would ask Google and an AI assistant.

An agent writes the first ones, and the owner can change them. They are kept with the site, so that every later audit and
every new look at the AI answers asks the same. They belong to one address, one country and one language: for other
customers there are others, and going back finds the old ones again.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from fastapi import HTTPException

from app.geo.audit_result import checked
from app.geo.olostep import MAX_QUESTIONS, asked
from app.geo.pages import line
from app.models import Site

MAX_SETS = 6  # of other customers, the oldest goes first
MAX_TEXT, MAX_QUERY, MAX_WORDS = 200, 80, 5  # as in questions.schema.json


def _for(site: Site) -> dict[str, Any]:
    return {"url": site.production_url, "country": site.country, "language": site.language}


def _fits(kept: dict[str, Any], site: Site) -> bool:
    return all(kept[key] == value for key, value in _for(site).items())


def saved(site: Site) -> dict[str, Any] | None:
    """Those for the customers that the site has now, as the workflow takes them. None: there are none."""
    kept = next((one for one in site.geo_questions or [] if _fits(one, site)), None)
    return {"version": 1, "names": kept["names"], "questions": kept["questions"]} if kept and kept["questions"] else None


def keep(site: Site, names: Sequence[str], questions: Sequence[dict[str, Any]]) -> None:
    """Call it with the site locked, before the commit."""
    others = [one for one in site.geo_questions or [] if not _fits(one, site)]
    site.geo_questions = [{**_for(site), "names": list(names), "questions": list(questions)}, *others][:MAX_SETS]


def read_questions(found: dict[str, Any]) -> dict[str, Any]:
    """What the agent has written: the form is that of the schema, and each question has an id besides."""
    questions = found.get("questions")
    bare = [{k: v for k, v in q.items() if k != "id"} if isinstance(q, dict) else q for q in questions] if isinstance(questions, list) else questions
    checked("questions", {**found, "questions": bare})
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
    if len(given) > MAX_QUESTIONS:
        raise _wrong(f"At most {MAX_QUESTIONS} questions")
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
    keep(site, before["names"] if before else [], questions)
