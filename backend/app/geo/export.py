"""The report as a file: all of it for people and their tools (JSON), and what matters for reading (Markdown).

The Markdown stays short enough to be read: up to 200 lines for a report of the usual size. The texts of the AI answers, their
sources and what Google shows are only in the JSON."""
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

from fastapi.encoders import jsonable_encoder

from app.geo.by_name import GOOGLE
from app.geo.olostep import asked

# Nothing that a stranger wrote may turn into a link, a picture, HTML or a heading of the file.
MARKUP = re.compile(r"([\\`*_\[\]<>|~#!&])")
# GitHub makes a link of a bare address too.
BARE = re.compile(r"\b(https?|ftp|mailto|xmpp)(?=:)|\b(www)(?=\.)", re.I)
HONEST = "Nobody can guarantee a place in AI answers. This shows what is missing."
NOT_LOCAL = "The searches were made by Claude’s own web search, so these are not the local results of Google."
FROM_GOOGLE = "The questions were searched for in Google itself, for the country of the customers. In their city it can look different."
CHANGE = "AI answers change by themselves. One measurement proves nothing, in either direction."

ENOUGH_COMPETITORS = 4
MAX_PLACES = 3  # of one finding
MAX_SITES = 10  # that the answers cite
REST = "in the JSON file"

FINDING = ("check", "severity", "title", "places", "why", "fix", "fixable_by", "ask", "answers", "evidence", "state")
ONLY_FOR_THE_WINDOW = ("id", "stopping", "next_look", "can_retry", "retry_credits")
SEVERITY = {"blocker": "Blocker", "important": "Important", "nice": "Nice to have"}
NAMES = {
    "reachable": "Opening the site",
    "search_bots": "Search crawlers",
    "indexable": "noindex and nosnippet",
    "text_in_html": "Text without JavaScript",
    "title": "Titles",
    "description": "Descriptions",
    "translated": "Titles in other languages",
    "sitemap": "Sitemap",
    "canonical": "Canonical addresses",
    "language": "Language of the pages",
    "json_ld": "Structured data",
}
STATUS = {
    "cited": "Cited", "named": "Named", "absent": "Not mentioned", "not_shown": "No overview", "failed": "Failed", "stopped": "Stopped",
    "waiting": "Waiting",
}  # fmt: skip
KIND = {"competitor": "Competitor", "place": "Place to be listed", "other": "Other"}
OTHER_WISH = "People want something else"
NOT_CHECKED = "Not checked whether you can be listed there."  # an older research
NOT_ASKED = "–"


def as_json(shown: dict[str, Any]) -> str:
    """`shown`: what the window shows, app/geo/window.py. Without what only Pass can use."""

    def findings(part: dict[str, Any] | None) -> dict[str, Any] | None:
        return part and {**part, "findings": [{key: f[key] for key in FINDING if key in f} for f in part["findings"]]}

    report = {
        "version": 1,
        "made_with": "Pass",
        "about": " ".join([HONEST, FROM_GOOGLE if shown["google"] else NOT_LOCAL, *([CHANGE] if shown["answers"] else [])]),
        "address": shown["address"],
        "warning": shown["warning"],
        "checks": findings(shown["scan"]),
        "review": findings(shown["review"]),
        "hidden_by_owner": len(shown["hidden"]),
        "research": shown["research"],
        "google": shown["google"],
        "ai_answers": shown["answers"] and {key: value for key, value in shown["answers"].items() if key not in ONLY_FOR_THE_WINDOW},
    }
    return json.dumps(jsonable_encoder(report), ensure_ascii=False, indent=2)


def _text(value: str | None) -> str:
    """On one line, so that it can't begin anything of its own."""
    return BARE.sub(r"\g<0>\\", MARKUP.sub(r"\\\1", " ".join((value or "").split())))


def _link(url: str) -> str:
    return "<" + quote(url, safe=":/?#[]@!$&'()*+,;=%~") + ">"


def _who(part: dict[str, Any]) -> str:
    return f"{_text(part['country'])}, {_text(part['language'])}"


def _table(*rows: Iterable[str]) -> Iterable[str]:
    """The first row is the head."""
    head, *others = (list(row) for row in rows)
    for row in (head, ["---"] * len(head), *others):
        yield f"| {' | '.join(row)} |"
    yield ""


# --- The findings -------------------------------------------------------------------------


def _finding(finding: dict[str, Any]) -> Iterable[str]:
    yield f"### {_text(finding['title'])}"
    yield f"- **{SEVERITY[finding['severity']]}:** {_text(finding['why'])}"
    yield f"- **What to do:** {_text(finding['fix'])}"
    places = finding["places"]
    for number, place in enumerate(places[:MAX_PLACES], 1):
        where = "`" + place["file"].replace("`", "") + "`" if place.get("file") else _link(place["url"])
        more = f" · {len(places) - MAX_PLACES} more {REST}" if number == MAX_PLACES < len(places) else ""
        yield f"- {where}" + (f": “{_text(place['quote'])}”" if place["quote"] else "") + more
    if sources := finding.get("evidence"):
        yield "- Source: " + "; ".join(f"{_link(source['url'])} {_text(source['note'])}" for source in sources)
    if ask := finding.get("ask"):
        said = zip(ask, finding["answers"] or [""] * len(ask), strict=False)
        yield "- Only you know: " + " · ".join(_text(question) + (f" {_text(answer)}" if answer else "") for question, answer in said)
    yield ""


def _findings(shown: dict[str, Any]) -> Iterable[str]:
    """Whoever is given the report has to know that the owner has hidden some, but not what they are."""
    parts = [part for part in (shown["review"], shown["scan"]) if part]
    if not parts:
        return
    yield "## Findings\n"
    order = list(SEVERITY)
    findings = sorted((f for part in parts for f in part["findings"]), key=lambda f: order.index(f["severity"]))
    for finding in findings:
        yield from _finding(finding)
    if hidden := len(shown["hidden"]):
        yield f"Hidden by the owner: {hidden}\n"
    elif not findings:
        yield "Nothing to fix was found.\n"


# --- The questions ------------------------------------------------------------------------


def _rows(shown: dict[str, Any]) -> list[dict[str, Any]]:
    """Every question once, with what each part of the report knows about it. The AI answers come first: their numbers are
    those of the window. The one that asks for the site by its name is the last and has no number."""
    rows: dict[str, dict[str, Any]] = {}

    def row(text: str, by_name: bool = False) -> dict[str, Any]:
        return rows.setdefault(asked(text), {"text": text, "by_name": by_name, "other_wish": False, "google": None, "came_up": None, "cells": {}})

    if answers := shown["answers"]:
        for question in answers["questions"]:
            row(question["text"], question["by_name"])["cells"] = {c["engine"]: c for c in answers["answers"] if c["question"] == question["id"]}
    if google := shown["google"]:
        for search in google["searches"]:
            row(search["text"], search["by_name"])["google"] = search
    if research := shown["research"]:
        for question in research["questions"]:
            row(question["text"]).update(came_up=question["site_in_results"], other_wish=question["other_wish"])
    return sorted(rows.values(), key=lambda r: r["by_name"])


def _in_google(search: dict[str, Any] | None) -> str:
    """Never “not in Google”: only so many results were looked at."""
    if search is None:
        return NOT_ASKED
    if search["state"] == "failed":
        return "Not looked up"
    if place := search["place"]:
        said = f"Place {place['position']}"
    elif search["looked"]:
        said = f"Not in the first {search['looked']}" + (f", {search['hidden']} unknown" if search["hidden"] else "")
    else:
        said = f"{search['hidden']} unknown" if search["hidden"] else "No results"
    return said + (", approximate" if search["approximate"] else "")


def _in_answer(cell: dict[str, Any] | None) -> str:
    if cell is None:
        return NOT_ASKED
    said = f"Repeats your {cell['repeats']}" if cell["repeats"] else STATUS[cell["status"]]
    said += f" as {_text(' or '.join(cell['names']))}" if cell["names"] else ""
    before = cell["before"] and cell["before"]["status"]
    marks = (cell["unsure"] and "not certain", cell["similar"] and "similar name", before and before != cell["status"] and f"was: {STATUS[before]}")
    return ", ".join([said, *filter(None, marks)])


def _legend(rows: list[dict[str, Any]], shown: dict[str, Any]) -> Iterable[str]:
    """What the words in the table mean, of those that are in it."""
    searches = [r["google"] for r in rows if r["google"]]
    cells = [c for r in rows for c in r["cells"].values()]
    if any(r["other_wish"] for r in rows):
        yield f"{OTHER_WISH}: whoever searches for this does not look for what the site offers. Not being there is no loss."
    if any(s["state"] == "failed" for s in searches):
        yield "Not looked up: " + "; ".join(dict.fromkeys(_text(s["why"]) for s in searches if s["state"] == "failed")) + "."
    if any(s["hidden"] and not s["place"] for s in searches):
        yield "Unknown: a result without an address, which could be the site."
    if any(s["approximate"] for s in searches):
        yield "Approximate: Olostep could not search from the country of the customers."
    if names := shown["answers"] and shown["answers"]["names"]:
        yield f"Named: the answer has the address of the site or a name that its owner has confirmed: {_text(', '.join(names))}."
    if repeated := [what for what in ("name", "address") if any(c["repeats"] == what for c in cells)]:
        yield f"Repeats your {' or '.join(repeated)}: the question already has it. Read the answer to see whether it knows you."
    if any(c["unsure"] for c in cells):
        yield "Not certain: only the first part of the answer is kept, and the names were confirmed later. The next check reads all of it."
    if any(c["similar"] for c in cells):
        yield "Similar name: it is in the answer, or in the title of a source without an address. Check whether it is you. It is not counted."
    if whys := dict.fromkeys(_text(c["why"]) for c in cells if c["why"]):
        yield f"No answer: {'; '.join(whys)}."


def _questions(rows: list[dict[str, Any]], shown: dict[str, Any]) -> Iterable[str]:
    google, answers, research = shown["google"], shown["answers"], shown["research"]
    if not rows:
        return
    yield "## Questions of customers\n"
    if google:
        yield f"Google · {google['made_at'][:10]} · {_who(google)}. {FROM_GOOGLE}\n"
    elif research:
        yield f"{NOT_LOCAL}\n"
    if answers:
        yield f"AI answers · {answers['asked_at'][:10]} · {_who(answers)}. {CHANGE}\n"
    engines = answers["engines"] if answers else []
    head = ["#", "Question", *(["Google"] if google else ["Claude’s search"] if research else []), *(e["name"] for e in engines)]
    lines = []
    for number, row in enumerate(rows, 1):
        text = f"By name: {_text(row['text'])}" if row["by_name"] else _text(row["text"]) + (f" · **{OTHER_WISH}**" if row["other_wish"] else "")
        found = {None: NOT_ASKED, True: "Came up", False: "Did not come up"}[row["came_up"]]
        lines.append([
            "" if row["by_name"] else str(number), text, *([_in_google(row["google"])] if google else [found] if research else []),
            *(_in_answer(row["cells"].get(e["id"])) for e in engines),
        ])  # fmt: skip
    yield from _table(head, *lines)
    legend = [f"- {line}" for line in _legend(rows, shown)]
    yield from [*legend, ""] if legend else []


def _cited_sites(answers: dict[str, Any]) -> Iterable[str]:
    """Which sites the answers lean on, the own one first."""
    of, own, sites, left = answers["total"]["of"], answers["total"]["cited"], answers["cited_sites"], answers["cited_left_out"]
    if not of:
        return
    number = {q["id"]: q["number"] for q in answers["questions"] if not q["by_name"]}
    came = [c for c in answers["answers"] if c["question"] in number and c["status"] in ("cited", "named", "absent")]

    def line(name: str, kind: str, count: int, questions: Iterable[str]) -> list[str]:
        return [name, kind, f"{count} of {of}", ", ".join(str(number[q]) for q in questions)]

    yield "## Sites AI cites\n"
    if own or sites:
        yield from _table(
            ["Site", "Type", "Cited in answers", "Questions"],
            line("This site", "", own, dict.fromkeys(c["question"] for c in came if c["status"] == "cited")),
            *(line(_text(s["host"]), KIND[s["kind"]], s["answers"], s["questions"]) for s in sites[:MAX_SITES]),
        )
        if len(sites) > MAX_SITES:
            yield f"{len(sites) - MAX_SITES} more are {REST}.\n"
    else:
        yield "These answers cite no sites that can be shown.\n" if any(left.values()) else "These answers cite no sites.\n"
    lacks = [f"{n} {what}" for n, what in ((left["hidden"], "without an address"), (left["more"], "that did not fit")) if n]
    if lacks:
        yield f"Sources that are not in this list, cited or not: {', '.join(lacks)}.\n"
    heard = {c["engine"] for c in came}
    if silent := [e["name"] for e in answers["engines"] if e["id"] not in heard]:
        yield f"Counted by {', '.join(e['name'] for e in answers['engines'] if e['id'] in heard)}. No answers from {', '.join(silent)}.\n"


# --- The others ---------------------------------------------------------------------------


def _counted(count: dict[str, int]) -> str:
    return f"cited in {count['cited']} of {count['of']}, named in {count['named']}"


def _known(rows: list[dict[str, Any]], shown: dict[str, Any]) -> Iterable[str]:
    """The numbers of the report, each on a line."""
    google, answers, research = shown["google"], shown["answers"], shown["research"]
    if research:
        yield "Customers: " + _text(" · ".join(filter(None, (research["country"], research["language"], research["market_said"]))))
    if named := research and research["found_by_name"]:
        whose = "By its name" if named["source"] == GOOGLE else "By its name, in Claude’s own search"
        yield f"{whose}: {_text(named['note'].rstrip('.'))}." + (f" {_link(named['url'])}" if named["url"] else "")
    if some := [r for r in rows if not r["by_name"] and (r["google"] if google else r["came_up"] is not None)]:
        came = sum(bool(r["google"]["place"] if google else r["came_up"]) for r in some)
        others = sum(r["other_wish"] for r in some)
        yield (
            f"{'Google' if google else 'Claude’s search'}: the site came up for {came} of {len(some)} question{'' if len(some) == 1 else 's'}"
            + (f". For {others} of them people want something else" if others else "") + "."
        )  # fmt: skip
    if answers:
        total, by_name = answers["total"], {q["id"] for q in answers["questions"] if q["by_name"]}

        def to_check(named: bool) -> str:
            """Answers that have the name or the address only as the question has it: nobody but a person can tell what they are worth."""
            number = sum(bool(c["repeats"]) for c in answers["answers"] if (c["question"] in by_name) == named)
            return f", {number} to check" if number else ""

        yield f"AI answers: cited in {total['cited']} of {total['of']}, named without a link to the site in {total['named']}{to_check(False)}."
        if name := answers["by_name"]:
            yield f"AI answers by its name, counted apart: {_counted(name)}{to_check(True)}."
        if then := answers["compared"]:
            days = " to ".join(dict.fromkeys((then["since"][:10], then["until"][:10])))
            yield f"Of the {then['now']['of']} AI answers that are there both times: {_counted(then['before'])} on {days}, {_counted(then['now'])} now."
    if research and research["note"]:
        yield f"The research: {_text(research['note'])}"
    if review := shown["review"]:
        yield f"Code read on {review['made_at'][:10]} at commit `{review['commit'][:7]}`."


def _competitors(rivals: list[dict[str, Any]]) -> Iterable[str]:
    yield "## Competitors\n"
    if (n := len(rivals)) < ENOUGH_COMPETITORS:
        yield f"The search found few direct competitors: {n}. So this comparison says little about the market.\n"
    for rival in rivals:
        strengths = "; ".join(f"{_text(s['text'])} {_link(s['url'])}" for s in rival["strengths"])
        nothing = "Nothing certain was found on its pages." if rival["opened"] else "Its pages were not opened, so nothing is said about it."
        yield f"- **{_text(rival['name'])}** {_link(rival['url'])} {strengths or nothing}"
    yield ""


def _listing(place: dict[str, Any]) -> str:
    how = place.get("how")
    can = f"{_text(how['what'].rstrip('.'))}, as {_link(how['url'])} says." if how else NOT_CHECKED
    return f"- **{_text(place['name'])}** {_link(place['url'])} {_text(place['why'].rstrip('.'))}. {can}"


def _checks(scan: dict[str, Any]) -> Iterable[str]:
    yield f"## Checks of the live site · {scan['checked_at']:%Y-%m-%d}\n"
    yield from (
        f"- {NAMES[c['check']]}: {c['status']}" + (f" · {_text(c['note'])}" if c["note"] else "") for c in scan["checks"] if c["status"] != "passed"
    )
    if passed := [NAMES[c["check"]] + (f" ({_text(c['note'])})" if c["note"] else "") for c in scan["checks"] if c["status"] == "passed"]:
        yield f"- Passed: {', '.join(passed)}"
    yield ""


def as_markdown(shown: dict[str, Any]) -> str:
    research, review, rows = shown["research"], shown["review"], _rows(shown)
    lines = [f"# GEO report · {_text(shown['address'])}\n", f"{HONEST}\n"]
    if shown["warning"]:
        lines.append(f"**{_text(shown['warning'])}.** So there are no findings about its code.\n")
    said = [f"{_text(part['summary'])}\n" for part in (review, research) if part and part["summary"]]
    known = [f"- {line}" for line in _known(rows, shown)]
    if said or known:
        lines += ["## Summary\n", *said, *known, ""]
    lines += _findings(shown)
    lines += _questions(rows, shown)
    if shown["answers"]:
        lines += _cited_sites(shown["answers"])
    if research:
        lines += _competitors(research["competitors"])
        if places := research["places_to_be_listed"]:
            lines += ["## Places to be listed\n", *map(_listing, places), ""]
    if shown["scan"]:
        lines += _checks(shown["scan"])
    if rows:
        lines.append(f"The full AI answers with their sources, what Google shows and what each question lacks are {REST}.")
    return "\n".join(lines).rstrip() + "\n"
