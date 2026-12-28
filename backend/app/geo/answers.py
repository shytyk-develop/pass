"""What AI assistants answer to the questions of a site, measured now and then: starting, stopping, going on, and what it says.

One measurement is a row of `geo_reports` of the kind `answers`. It is never a part of an audit, though an audit begins one:
no report waits for it, and repeating an audit cannot pay for it again. What Olostep has been given is a batch with a number,
one for each assistant. The number is kept at once, and whatever happens after that, the batch is read and never made anew.
The work itself is in app/geo/answers_job.py.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.geo.addresses import is_page_on_platform
from app.geo.audits import not_so_fast
from app.geo.olostep import ENGINES, OPEN, answers_price, is_own, site_of, spent, why
from app.geo.questions import NAME, saved
from app.models import GeoReport, Site
from app.versions import lock_site

ANSWERS = "answers"
RUNNING, DONE, FAILED, STOPPED = "running", "done", "failed", "stopped"
# After the questions were handed over, Pass looks again at these times, and not more often.
LOOK_AT = tuple(timedelta(minutes=n) for n in (7, 10, 15, 40))
# What an assistant has said about the site. `not_shown`: Google has no overview for this question.
ANSWERED = ("cited", "named", "absent")
SETTLED = (*ANSWERED, "not_shown")
MAX_BEFORE = 400
MAX_PAGES = 5  # of one site that the answers cite: as in the window
# Another try would end in the same way.
NOT_AGAIN = ("olostep_country",)


async def newest(session: AsyncSession, site_id: uuid.UUID, *having: Any) -> GeoReport | None:
    return await session.scalar(
        select(GeoReport)
        .where(GeoReport.site_id == site_id, GeoReport.kind == ANSWERS, *having)
        .order_by(GeoReport.created_at.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )


def status_of(answer: dict[str, Any]) -> str:
    return answer["site"] if answer["state"] == "answered" else answer["state"]


def _history(last: GeoReport | None) -> list[dict[str, Any]]:
    """What was known before the next measurement: of each question, assistant and country the latest answer."""
    if last is None:
        return []
    data = last.data
    texts = {q["id"]: q["text"] for q in data["questions"]}
    news = [
        {"country": data["country"], "engine": engine, "text": texts[a["id"]], "status": status_of(a), "at": found["asked_at"]}
        for engine, found in data["results"].items()
        for a in found["answers"]
        if status_of(a) in SETTLED and found["asked_at"]
    ]
    new = {_about(one) for one in news}
    return [*news, *(one for one in data["before"] if _about(one) not in new)][:MAX_BEFORE]


def _about(one: dict[str, Any]) -> tuple[str, str, str]:
    # The very same text: a question in other words is another one, and its history begins anew.
    return one["country"], one["engine"], one["text"]


async def begin(session: AsyncSession, site: Site, questions: dict[str, Any], country: str, language: str) -> GeoReport | None:
    """A new measurement. None: one is going on already. Call it with the site locked, before the commit."""
    if await newest(session, site.id, GeoReport.status == RUNNING):
        return None
    last = await newest(session, site.id, GeoReport.data["url"].astext == site.production_url)
    report = GeoReport(
        id=uuid.uuid4(), site_id=site.id, kind=ANSWERS, status=RUNNING, created_at=func.clock_timestamp(),
        data={
            "url": site.production_url, "country": country, "language": language, "names": questions["names"],
            "questions": [{**{key: q[key] for key in ("id", "text", "query")}, "by_name": q["intent"] == NAME} for q in questions["questions"]],
            "send": list(ENGINES),  # who has still to be asked
            "results": {}, "before": _history(last), "now": None, "round": 0, "looks": 0, "look_now": False,
            "limit": answers_price(len(questions["questions"])),
        },
    )  # fmt: skip
    session.add(report)
    return report


async def start(session: AsyncSession, site: Site, credits: int) -> uuid.UUID | None:
    """“Check AI answers again”: the same questions, without an audit. `credits`: the limit that the person has seen."""
    await lock_site(session, site.id)
    await session.refresh(site, ["production_url", "country", "language", "geo_questions"])
    questions = saved(site)
    if questions is None:
        message = "There are no questions yet. Run a full audit first"
        raise HTTPException(status_code=409, detail={"code": "no_questions", "message": message})
    price = answers_price(len(questions["questions"]))
    if price > credits:
        message = f"The questions have changed since then, and this would take up to {price} credits now. Look again and start anew"
        raise HTTPException(status_code=409, detail={"code": "price_changed", "message": message})
    last = await newest(session, site.id)
    if last is not None and last.status != RUNNING:
        not_so_fast(last.created_at, "check")
    report = await begin(session, site, questions, site.country or "", site.language or "")
    await session.commit()
    return report and report.id


async def stop(session: AsyncSession, site: Site) -> GeoReport | None:
    """Ask for the end. What is ready stays. None: there is nothing to stop."""
    await lock_site(session, site.id)
    report = await newest(session, site.id, GeoReport.status == RUNNING)
    if report is not None and report.stop_requested_at is None:
        report.stop_requested_at = datetime.now(timezone.utc)
    await session.commit()
    return report


def _is_open(found: dict[str, Any] | None) -> bool:
    return bool(found and found["batch"] and found["state"] in OPEN)


def open_engines(report: GeoReport) -> list[str]:
    """Those with a batch that has still to be read."""
    return [name for name in ENGINES if _is_open(report.data["results"].get(name))]


def never_asked(report: GeoReport) -> list[str]:
    """Those that nothing was ordered from, so that asking them is not paying twice.

    Not one whose fate nobody knows (`unsure`), and not one that this customers’ country rules out.
    """
    results = report.data["results"]
    some = [name for name in ENGINES if name not in results or (results[name]["state"] in ("failed", "stopped") and not results[name]["batch"])]
    return [name for name in some if results.get(name, {}).get("why") not in NOT_AGAIN]


def can_retry(report: GeoReport, site: Site) -> bool:
    return report.status != RUNNING and report.data["url"] == site.production_url and bool(open_engines(report) or never_asked(report))


def retry_price(report: GeoReport) -> int:
    """What trying again may cost: nothing, if it only reads."""
    missing = never_asked(report)
    return answers_price(len(report.data["questions"]), len(missing)) if missing else 0


async def retry(session: AsyncSession, site: Site, credits: int) -> uuid.UUID | None:
    """Read what is ordered already, and order only what never was. None: there is nothing to do."""
    await lock_site(session, site.id)
    await session.refresh(site, ["production_url"])
    report = await newest(session, site.id)
    if report is None or not can_retry(report, site):
        await session.commit()
        return None
    if (price := retry_price(report)) > credits:
        message = f"This would take up to {price} credits by now. Look again and start anew"
        raise HTTPException(status_code=409, detail={"code": "price_changed", "message": message})
    data, missing = report.data, never_asked(report)
    results = {name: found for name, found in data["results"].items() if name not in missing}
    now = data["now"]
    if now and now["action"] == "send" and (report.dispatched_at or report.run_id):
        # This run may have begun, and what it has ordered is taken from it first. Only if there is none, another one starts.
        now = {**now, "again": True}
    else:
        now = report.run_id = report.dispatched_at = None
    report.data = {**data, "results": results, "send": missing, "looks": 0, "look_now": bool(open_engines(report)), "now": now}
    report.status, report.error, report.finished_at, report.stop_requested_at = RUNNING, None, None, None
    await session.commit()
    return report.id


# --- What the window shows ----------------------------------------------------------------


def _asked_at(report: GeoReport) -> str:
    """When the first of the assistants was asked."""
    return min((found["asked_at"] for found in report.data["results"].values() if found["asked_at"]), default=report.created_at.isoformat())


def asked_last(report: GeoReport) -> datetime:
    """When the last of those was asked that have still to answer."""
    times = [datetime.fromisoformat(at) for name in open_engines(report) if (at := report.data["results"][name]["asked_at"])]
    return max(times, default=report.created_at)


def next_look(report: GeoReport) -> datetime | None:
    """None: there is nothing to wait for, or no look is left."""
    looks = report.data["looks"]
    return asked_last(report) + LOOK_AT[looks] if open_engines(report) and looks < len(LOOK_AT) else None


def _engine(report: GeoReport, name: str) -> dict[str, Any]:
    found = report.data["results"].get(name)
    going = report.status == RUNNING
    if found is None:
        state = "waiting" if going else STOPPED if report.status == STOPPED else FAILED
        found = {"state": state, "why": None, "asked_at": None, "seconds": None, "credits": None, "batch": None}
    state = "waiting" if _is_open(found) else found["state"]
    if state == "unsure":
        state = FAILED
    said = why(found["why"]) if state != "waiting" or not going else None
    if state == FAILED and not said:
        said = report.error or "It was not asked"
    elif state == "waiting" and not going:
        said = said or "Olostep has the questions, and the answer has not been read yet"
    counted = {key: found.get(key) for key in ("canceled", "running", "done")}
    return {"id": name, "name": ENGINES[name], "state": state, "why": said, **{k: found[k] for k in ("asked_at", "seconds", "credits")}, **counted}


def _cells(report: GeoReport) -> Iterable[dict[str, Any]]:
    """One for each question and each assistant, in their order."""
    data = report.data
    before = {_about(one): one for one in data["before"]}
    engines = {name: _engine(report, name) for name in ENGINES}
    for question in data["questions"]:
        for name, engine in engines.items():
            found = data["results"].get(name, {"answers": []})
            answer = next((a for a in found["answers"] if a["id"] == question["id"]), None)
            status = status_of(answer) if answer else engine["state"]
            status = FAILED if status in ("ready", "gone") else status  # `why` tells what is behind it
            last = before.get((data["country"], name, question["text"]))
            # `site`: what the source counts for in `_cited`. None: it is the own site, which has a line of its own.
            sources = [
                {**source, "site": None if is_own(source["url"], data["url"]) else site_of(source["url"], data["country"])}
                for source in (answer.get("sources", []) if answer else [])
            ]
            yield {
                "question": question["id"], "engine": name, "status": status, "asked_at": engine["asked_at"],
                "why": why(answer.get("why")) if answer else engine["why"] or ("No answer came to this question" if status == FAILED else None),
                **{key: answer[key] if answer and answer["state"] == "answered" else None for key in ("in_sources", "similar", "searched", "hidden", "more_sources", "cut")},
                "text": answer.get("text") if answer else None, "sources": sources,
                "before": last and {"status": last["status"], "at": last["at"]},
            }  # fmt: skip


def _count(statuses: Iterable[str]) -> dict[str, int]:
    some = [s for s in statuses if s in ANSWERED]
    return {"cited": some.count("cited"), "named": some.count("named"), "of": len(some)}


def _compared(cells: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Then and now, only over the answers that are there both times."""
    both = [c for c in cells if c["status"] in ANSWERED and c["before"] and c["before"]["status"] in ANSWERED]
    if not both:
        return None
    then = [c["before"]["at"] for c in both]
    changed = sum(c["status"] != c["before"]["status"] for c in both)
    return {
        "before": _count(c["before"]["status"] for c in both), "now": _count(c["status"] for c in both), "changed": changed,
        "since": min(then), "until": max(then),
    }  # fmt: skip


def _kind_of(research: dict[str, Any] | None, data: dict[str, Any]) -> Callable[[str], str]:
    """What the research says about a site. It knows nothing about the sites of customers from elsewhere."""
    if research is None or any(research[key] != data[key] for key in ("country", "language")):
        return lambda host: "other"
    # A competitor that has only a page on a platform does not make a competitor of the platform.
    rivals = [c["url"] for c in research["competitors"] if not is_page_on_platform(c["url"])]
    places = [p["url"] for p in research["places_to_be_listed"]]
    # The site itself, or a part of it such as shop.example.com.
    known = {kind: tuple(f".{site_of(url, data['country'])}" for url in urls) for kind, urls in (("competitor", rivals), ("place", places))}

    def kind(host: str) -> str:
        return next((kind for kind, ends in known.items() if f".{host}".endswith(ends)), "other")

    return kind


# What two addresses of one page may differ in. `pagesOf` in the window goes by the same.
SAME_PAGE = re.compile(r"^https?://(?:www\.)?|/$", re.I)


def _cited(answers: Iterable[dict[str, Any]], data: dict[str, Any], research: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The sites that these answers cite, but for the own one: `total` says how often that is. An answer counts once for
    a site, however many of its pages it cites. Those that come up most are first, and of two that do as often, the one
    that came first."""
    sites: dict[str, dict[str, Any]] = {}
    for answer in answers:
        cell = (answer["question"], answer["engine"])
        for source in answer["sources"]:
            if not source["cited"] or not source["site"]:
                continue
            site = sites.setdefault(source["site"], {"cells": {}, "pages": {}})
            page = site["pages"].setdefault(SAME_PAGE.sub("", source["url"]), {"url": source["url"], "title": "", "cells": {}})
            page["title"] = page["title"] or source["title"]
            site["cells"][cell] = page["cells"][cell] = True
    kind = _kind_of(research, data)

    def most_first(some: Iterable[Any]) -> list[Any]:
        return sorted(some, key=lambda one: -len(one["cells"]))

    return [
        {
            "host": site["host"], "kind": kind(site["host"]), "answers": len(site["cells"]),
            "questions": list(dict.fromkeys(question for question, _ in site["cells"])),
            "engines": [name for name in ENGINES if any(engine == name for _, engine in site["cells"])],
            "pages": [{"url": page["url"], "title": page["title"]} for page in most_first(site["pages"].values())[:MAX_PAGES]],
        }
        for site in most_first({"host": host, **site} for host, site in sites.items())
    ]  # fmt: skip


def shown(report: GeoReport, site: Site, research: dict[str, Any] | None) -> dict[str, Any]:
    """All of it, with the texts of the answers. `research`: the latest one, `audits.latest_research`."""
    data = report.data
    cells, results = list(_cells(report)), data["results"]
    going = report.status == RUNNING
    # The question about the name is counted by itself: that it is known says nothing about who finds it.
    named = {q["id"] for q in data["questions"] if q.get("by_name")}
    others = [c for c in cells if c["question"] not in named]
    counted = [c for c in others if c["status"] in ANSWERED]
    # The others have a number, the same in the window and in the file, and that one comes last.
    questions = sorted(data["questions"], key=lambda q: q["id"] in named)
    due = next_look(report) if going and data["now"] is None and not data["send"] and not data["look_now"] else None
    return {
        "id": report.id,
        "status": report.status,
        "stopping": going and report.stop_requested_at is not None,
        "error": report.error,
        "asked_at": _asked_at(report),
        "next_look": due,
        "country": data["country"],
        "language": data["language"],
        "run_url": report.run_url,
        "questions": [
            {"id": q["id"], "text": q["text"], "by_name": q["id"] in named, "number": None if q["id"] in named else n}
            for n, q in enumerate(questions, 1)
        ],
        "engines": [_engine(report, name) for name in ENGINES],
        "answers": cells,
        "total": _count(c["status"] for c in others),
        "by_name": _count(c["status"] for c in cells if c["question"] in named) if named else None,
        "compared": _compared(others),
        "cited_sites": _cited(counted, data, research),
        # Sources that are not in the list, cited or not: without an address, and those that there was no room for.
        "cited_left_out": {"hidden": sum(c["hidden"] or 0 for c in counted), "more": sum(c["more_sources"] or 0 for c in counted)},
        "credits": {"limit": data["limit"], **spent(results.values())},
        "can_retry": can_retry(report, site),
        "retry_credits": retry_price(report) if can_retry(report, site) else 0,
    }


async def latest(session: AsyncSession, site: Site) -> GeoReport | None:
    return await newest(session, site.id, GeoReport.data["url"].astext == site.production_url)
