"""The report as a file: for people and their tools (JSON), and for reading (Markdown)."""
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

from fastapi.encoders import jsonable_encoder

from app.geo.audit_result import is_other_wish

# Nothing that a stranger wrote may turn into a link, a picture, HTML or a heading of the file.
MARKUP = re.compile(r"([\\`*_\[\]<>|~#!&])")
# GitHub makes a link of a bare address too.
BARE = re.compile(r"\b(https?|ftp|mailto|xmpp)(?=:)|\b(www)(?=\.)", re.I)
HONEST = "Nobody can guarantee a place in AI answers. This shows what is missing."
NOT_LOCAL = "The searches were made by Claude’s own web search, so these are not the local results of Google."
FROM_GOOGLE = "The questions were searched for in Google itself, for the country of the customers. In their city it can look different."
CHANGE = "AI answers change by themselves. One measurement proves nothing, in either direction."

NO_LOCAL = "No local answer was found."
ENOUGH_COMPETITORS = 4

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
ANSWERS = {"yes": "The site answers it", "partly": "The site answers a part of it", "no": "The site does not answer it"}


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
        "research": shown["research"],
        "google": shown["google"],
        "ai_answers": shown["answers"] and {key: value for key, value in shown["answers"].items() if key not in ONLY_FOR_THE_WINDOW},
    }
    return json.dumps(jsonable_encoder(report), ensure_ascii=False, indent=2)


def _text(value: str | None) -> str:
    return BARE.sub(r"\g<0>\\", MARKUP.sub(r"\\\1", value or ""))


def _link(url: str) -> str:
    return "<" + quote(url, safe=":/?#[]@!$&'()*+,;=%~") + ">"


def _finding(finding: dict[str, Any]) -> Iterable[str]:
    yield f"### {_text(finding['title'])}\n"
    yield f"{SEVERITY[finding['severity']]} · {_text(finding['why'])}\n"
    yield f"**What to do:** {_text(finding['fix'])}\n"
    for place in finding["places"]:
        where = "`" + place["file"].replace("`", "") + "`" if place.get("file") else _link(place["url"])
        yield f"- {where}" + (f": “{_text(place['quote'])}”" if place["quote"] else "")
    for source in finding.get("evidence", []):
        yield f"- Source: {_link(source['url'])} {_text(source['note'])}"
    for question, answer in zip(finding.get("ask", []), finding["answers"] or [""] * 5):
        yield f"- Only you know: {_text(question)}" + (f" {_text(answer)}" if answer else "")
    yield ""


# What would begin a list, or make a heading of the line above.
START = re.compile(r"^(\s*)([-+=]|\d+(?=[.)]))")


def _quote(text: str) -> Iterable[str]:
    """Several lines of somebody else, and nothing in them is Markdown."""
    for line in text.split("\n"):
        begin = START.match(line)
        safe = _text(line)
        if begin:
            safe = re.sub(r"^(\s*\d+)([.)])", r"\1\\\2", safe) if begin[2][0].isdigit() else f"{begin[1]}\\{safe[len(begin[1]):]}"
        yield f"> {safe}".rstrip()


def _credits(spent: dict[str, Any], limit: int | None = None) -> str:
    said = f"{spent['known']:g}" + (f", and for {spent['unknown']} more Olostep has not said" if spent["unknown"] else "")
    return f"Credits taken at Olostep: {said}" + (f". The limit was {limit}" if limit is not None else "") + "."


def _google(google: dict[str, Any]) -> Iterable[str]:
    yield f"## Google · {google['made_at'][:10]}\n"
    yield f"{FROM_GOOGLE} Country: {_text(google['country'])}, language: {_text(google['language'])}. {_credits(google['credits'])}\n"
    for search in google["searches"]:
        yield f"### {BY_NAME if search['by_name'] else ''}{_text(search['text'])}\n"
        yield f"Searched for: {_text(search['query'])}\n"
        if search["state"] == "failed":
            yield f"It could not be looked up: {_text(search['why'])}.\n"
            continue
        if place := search["place"]:
            yield f"The site is at place {place['position']}: {_link(place['url'])}\n"
        elif not search["looked"] and not search["hidden"]:
            yield "Google had no results for it.\n"
        else:
            yield f"The site is not among the first {search['looked']} results." + (
                f" {search['hidden']} more had no address, and one of them could be the site." if search["hidden"] else ""
            ) + "\n"
        if search["approximate"]:
            yield "These results are approximate: Olostep could not search from this country.\n"
        if search["above"]:
            yield f"Above it: {_text(', '.join(search['above']))}\n"
        yield from (f"{r['position']}. {_link(r['url'])} {_text(r['title'])}" for r in search["results"])
        yield ""


STATUS = {
    "cited": "Cited", "named": "Named", "absent": "Not mentioned", "not_shown": "No overview", "failed": "Failed", "stopped": "Stopped",
    "waiting": "Waiting",
}  # fmt: skip


BY_NAME = "By name: "
KIND = {"competitor": "Competitor", "place": "Place to be listed", "other": "Other"}
MAX_SITES = 10  # that the answers cite. All of them are in the JSON


def _counted(count: dict[str, int]) -> str:
    return f"cited in {count['cited']} of {count['of']}, named in {count['named']}"


def _cited_sites(answers: dict[str, Any]) -> Iterable[str]:
    """Which sites the answers lean on, the own one first."""
    of, own, sites, left = answers["total"]["of"], answers["total"]["cited"], answers["cited_sites"], answers["cited_left_out"]
    if not of:
        return
    number = {q["id"]: q["number"] for q in answers["questions"] if not q["by_name"]}
    came = [c for c in answers["answers"] if c["question"] in number and c["status"] in ("cited", "named", "absent")]

    def line(name: str, kind: str, count: int, questions: Iterable[str]) -> str:
        return f"| {name} | {kind} | {count} of {of} | {', '.join(str(number[q]) for q in questions)} |"

    yield "### Sites AI cites\n"
    if own or sites:
        yield "| Site | Type | Cited in answers | Questions |"
        yield "| --- | --- | --- | --- |"
        yield line("This site", "", own, dict.fromkeys(c["question"] for c in came if c["status"] == "cited"))
        yield from (line(_text(s["host"]), KIND[s["kind"]], s["answers"], s["questions"]) for s in sites[:MAX_SITES])
        yield ""
        if len(sites) > MAX_SITES:
            yield f"{len(sites) - MAX_SITES} more are in the JSON file.\n"
    else:
        yield "These answers cite no sites that can be shown.\n" if any(left.values()) else "These answers cite no sites.\n"
    lacks = [f"{n} {what}" for n, what in ((left["hidden"], "without an address"), (left["more"], "that did not fit")) if n]
    if lacks:
        yield f"Sources that are not in this list, cited or not: {', '.join(lacks)}.\n"
    heard = {c["engine"] for c in came}
    if silent := [e["name"] for e in answers["engines"] if e["id"] not in heard]:
        yield f"Counted by {', '.join(e['name'] for e in answers['engines'] if e['id'] in heard)}. No answers from {', '.join(silent)}.\n"


def _ai_answers(answers: dict[str, Any]) -> Iterable[str]:
    yield f"## AI answers · {answers['asked_at'][:10]}\n"
    total = answers["total"]
    by_name = {q["id"] for q in answers["questions"] if q["by_name"]}

    def to_check(named: bool) -> str:
        """Answers that have the name or the address only as the question has it: nobody but a person can tell what they are worth."""
        number = sum(bool(c["repeats"]) for c in answers["answers"] if (c["question"] in by_name) == named)
        return f", {number} to check" if number else ""

    yield f"Cited in {total['cited']} of {total['of']} answers, named without a link to the site in {total['named']}{to_check(False)}. {CHANGE}\n"
    if name := answers["by_name"]:
        yield f"Found by name, counted apart: {_counted(name)}{to_check(True)}.\n"
    if answers["names"]:
        yield f"Named is an answer that has the address of the site or one of these names, which its owner has confirmed: {_text(', '.join(answers['names']))}.\n"
    if unsure := sum(c["unsure"] for c in answers["answers"]):
        yield f"Not certain: {unsure}. Only the first part of these answers is kept, and the names were confirmed later. The next check reads them whole.\n"
    if then := answers["compared"]:
        days = " to ".join(dict.fromkeys((then["since"][:10], then["until"][:10])))
        yield f"Of the {then['now']['of']} answers that are there both times: {_counted(then['before'])} on {days}, {_counted(then['now'])} now.\n"
    yield f"Country: {_text(answers['country'])}, language: {_text(answers['language'])}. {_credits(answers['credits'], answers['credits']['limit'])}\n"
    yield from _cited_sites(answers)
    names = {engine["id"]: engine["name"] for engine in answers["engines"]}
    for question in answers["questions"]:
        yield f"### {BY_NAME if question['by_name'] else str(question['number']) + '. '}{_text(question['text'])}\n"
        for cell in (c for c in answers["answers"] if c["question"] == question["id"]):
            before = cell["before"]
            was = f" (was: {STATUS[before['status']]}, {before['at'][:10]})" if before else ""
            status = f"Repeats your {cell['repeats']}" if cell["repeats"] else STATUS[cell["status"]]
            known_as = f" · as {_text(' or '.join(cell['names']))}" if cell["names"] else " · not certain" if cell["unsure"] else ""
            yield f"**{names[cell['engine']]}: {status}**{known_as}{was}" + (f" · {_text(cell['why'])}" if cell["why"] else "") + "\n"
            if cell["below"]:
                yield "The name is further down than the part of the answer that is kept.\n"
            if cell["repeats"]:
                yield f"The question already has your {cell['repeats']}. Read the answer to see whether it knows you.\n"
            if cell["similar"]:
                where = "A source without an address has your name or a similar one." if answers["names"] else "A similar name is in the answer."
                yield f"{where} Check whether it is you. It is not counted.\n"
            if cell["in_sources"] and cell["status"] != "cited":
                yield "The site is among the pages that were looked at, but the answer does not cite it.\n"
            if cell["text"]:
                yield from _quote(cell["text"])
                yield "> …\n" if cell["cut"] else ""
            yield from (f"- {'Cited' if s['cited'] else 'Looked at'}: {_link(s['url'])} {_text(s['title'])}" for s in cell["sources"])
            if more := (cell["more_sources"] or 0) + (cell["hidden"] or 0):
                yield f"- {more} more"
            yield ""


def _research(research: dict[str, Any]) -> Iterable[str]:
    yield "## Market\n"
    where = " · ".join(filter(None, (research["country"], research["language"], research["market_said"])))
    yield f"Customers: {_text(where)}\n"
    if research["summary"]:
        yield f"{_text(research['summary'])}\n"
    if research["note"]:
        yield f"{_text(research['note'])}\n"
    if "google" not in research["sources"]:
        yield f"{NOT_LOCAL}\n"
    yield "## Competitors\n"
    if len(research["competitors"]) < ENOUGH_COMPETITORS:
        n = len(research["competitors"])
        yield f"The search found few direct competitors: {n}. So this comparison says little about the market.\n"
    for rival in research["competitors"]:
        yield f"### {_text(rival['name'])}\n"
        yield f"{_link(rival['url'])}\n"
        yield from (f"- {_text(s['text'])} {_link(s['url'])}" for s in rival["strengths"])
        if not rival["strengths"]:
            opened = rival["opened"]
            yield "Nothing certain was found on its pages." if opened else "Its pages were not opened, so nothing is said about it."
        yield ""
    asked = len(research["questions"])
    yield "## Questions of customers\n"
    came = f"The site came up in the results for {research['site_in_results']} of {asked} question{'' if asked == 1 else 's'}."
    yield (came if asked else "No question was searched for, so nothing can be said here.") + "\n"
    for question in research["questions"]:
        yield f"### {_text(question['text'])}\n"
        yield f"Searched for: {_text(', '.join(question['searches']))}\n"
        if is_other_wish(question):
            yield f"{_text(question['missing'])}\n"
            continue
        yield ANSWERS[question["site_answers"]] + (f". Missing: {_text(question['missing'])}" if question["missing"] else "") + "\n"
        for source in question["who_answers"]:
            marks = [name for name, on in (("in the results", source["in_results"]), ("page opened", source["opened"])) if on]
            yield f"- {_link(source['url'])} {_text(source['why'])} ({', '.join(marks)})"
        if not any(source.get("local", True) for source in question["who_answers"]):
            yield NO_LOCAL + (" These pages are from elsewhere." if question["who_answers"] else "")
        yield ""
    if research["phrases"]:
        yield "## Words that customers use\n"
        yield from (f"- {_text(p['text'])}" + ("" if p["on_site"] else " (not on the site)") for p in research["phrases"])
        yield ""
    if research["places_to_be_listed"]:
        yield "## Places to be listed\n"
        yield from (f"- {_text(p['name'])} {_link(p['url'])} {_text(p['why'])}" for p in research["places_to_be_listed"])
        yield ""


def as_markdown(shown: dict[str, Any]) -> str:
    scan, review, research = shown["scan"], shown["review"], shown["research"]
    lines = [f"# GEO report · {_text(shown['address'])}\n", f"{HONEST}\n"]
    if shown["warning"]:
        lines.append(f"**{_text(shown['warning'])}.** So there are no findings about its code.\n")
    if review:
        lines.append(f"{_text(review['summary'])}\n")
        lines.append(f"Code read on {review['made_at'][:10]} at commit `{review['commit'][:7]}`.\n")
    if review and review["findings"]:
        lines.append("## What is missing on the site\n")
        lines += (line for f in review["findings"] for line in _finding(f))
    if scan:
        lines.append(f"## Checks of the live site · {scan['checked_at']:%Y-%m-%d}\n")
        lines += (line for f in scan["findings"] for line in _finding(f))
        lines += (f"- {NAMES[c['check']]}: {c['status']}" + (f" · {_text(c['note'])}" if c["note"] else "") for c in scan["checks"])
        lines.append("")
    if research:
        lines += _research(research)
    if shown["google"]:
        lines += _google(shown["google"])
    if shown["answers"]:
        lines += _ai_answers(shown["answers"])
    return "\n".join(lines).rstrip() + "\n"
