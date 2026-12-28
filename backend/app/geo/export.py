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

NO_LOCAL = "No local answer was found."
ENOUGH_COMPETITORS = 4

FINDING = ("check", "severity", "title", "places", "why", "fix", "fixable_by", "ask", "answers", "evidence", "state")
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
        "about": f"{HONEST} {NOT_LOCAL}",
        "address": shown["address"],
        "warning": shown["warning"],
        "checks": findings(shown["scan"]),
        "review": findings(shown["review"]),
        "research": shown["research"],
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


def _research(research: dict[str, Any]) -> Iterable[str]:
    yield "## Market\n"
    where = " · ".join(filter(None, (research["country"], research["language"], research["market_said"])))
    yield f"Customers: {_text(where)}\n"
    if research["summary"]:
        yield f"{_text(research['summary'])}\n"
    if research["note"]:
        yield f"{_text(research['note'])}\n"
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
    return "\n".join(lines).rstrip() + "\n"
