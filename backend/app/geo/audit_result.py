"""What the two agents of an audit have answered: whether it can be used at all, and what of it.

The files come from a run in the site's repository. The workflow has checked them already, but whoever can write
there can change the workflow, and both agents have read what strangers wrote. So nothing here is taken on trust: the
form, the sources and the quotes are checked once more, and what does not hold is left out.
"""
from __future__ import annotations

import asyncio
import io
import json
import re
import zipfile
import zlib
from collections.abc import Callable, Sequence
from functools import cache
from typing import Any
from urllib.parse import quote

from jsonschema import Draft202012Validator

from app.geo.addresses import is_of
from app.geo.addresses import read as read_address
from app.geo.audit import schema
from app.geo.claims import Live, names_in
from app.geo.pages import line
from app.github import GitHubClient, GitHubError

# MAX_ANSWER_BYTES in the workflow. An archive of it is smaller, but one of random bytes is a little larger.
FILE_BYTES = 204_800
ARCHIVE_BYTES = 2 * FILE_BYTES
MAX_SEARCHES, MAX_ADDRESSES, MAX_PAGES = 30, 300, 50
# Other ways to pack grow without end before Python looks at the limit. GitHub uses none of them.
PACKED = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
AT_ONCE = 5  # files that are read from GitHub at the same time
ADDRESS = re.compile(r"https?://\S{1,1000}")
# Pages that answer a question. The rules for a permit are no answer to “who organises a party”. As in the workflow.
ANSWERS = {"provider", "comparison"}
# So begins what is `missing`, if the results of a question are for other people, such as those who look for a job.
OTHER_WISH = "people who search this want something else"


class Unusable(Exception):
    """The answer cannot be shown. The text says why, for a person."""


WRONG = "Claude’s answer did not have the right form, so Pass can’t use it"
WRONG_FILE = "The file from GitHub did not have the right form, so Pass can’t use it"


def _no_number(name: str) -> None:
    raise ValueError(name)  # NaN and Infinity, which the database does not take


def unpack(archive: bytes, name: str, tidy: Callable[[str], str] = line) -> dict[str, Any]:
    """The one JSON file in the archive. An archive can be made to grow without end, so reading has a limit.

    `tidy`: what is done to each text. Without lines, unless somebody wants them.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as files:
            if files.namelist() != [name]:
                raise Unusable(WRONG)
            info = files.getinfo(name)
            if info.file_size > FILE_BYTES or info.compress_type not in PACKED:
                raise Unusable(WRONG)
            with files.open(name) as file:
                text = file.read(FILE_BYTES + 1)
        found = _clean(json.loads(text, parse_constant=_no_number), tidy)
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, EOFError, ValueError, RecursionError) as exc:
        raise Unusable(WRONG) from exc
    if len(text) > FILE_BYTES or not isinstance(found, dict):
        raise Unusable(WRONG)
    return found


def lines(text: str) -> str:
    """The same as `line` for each line, for a text that somebody is going to read as a whole."""
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line(one) for one in text.splitlines())).strip()


def _clean(value: Any, tidy: Callable[[str], str]) -> Any:
    """Texts without control characters, which the database does not take."""
    if isinstance(value, str):
        return tidy(value)
    if isinstance(value, list):
        return [_clean(one, tidy) for one in value]
    if isinstance(value, dict):
        return {line(key): _clean(one, tidy) for key, one in value.items()}
    return value


@cache
def _validator(name: str) -> Draft202012Validator:
    return Draft202012Validator(schema(name))


def checked(name: str, answer: Any) -> dict[str, Any]:
    # Only the first mistake, for our log: which one it is helps nobody else. Not what stood there: it may be private.
    if (wrong := next(_validator(name).iter_errors(answer), None)) is not None:
        raise Unusable(WRONG) from ValueError(f"{wrong.json_path}: {wrong.validator}")
    return answer


# --- The research -------------------------------------------------------------------------


def _log(found: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """The searches and the opened pages, as the workflow has read them from the log of the run.

    Of what a search has found only the addresses that the report names are in `urls`. `found` counts all of them,
    and `site` says whether the site was one.
    """

    def addresses(some: Any, most: int) -> list[str]:
        if not isinstance(some, list) or len(some) > most:
            raise Unusable(WRONG)
        return [url for url in some if isinstance(url, str) and ADDRESS.fullmatch(url)]

    searches = found.get("searches")
    if not isinstance(searches, list) or len(searches) > MAX_SEARCHES:
        raise Unusable(WRONG)
    kept = []
    for search in searches:
        match search:
            case {"query": str(query), "found": int(count), "site": bool(site), "urls": list(urls)}:
                shown = max(0, min(count, 1000))
                known = {"google": True} if search.get("google") is True else {}  # Google's own results, see olostep.py
                kept.append({"query": query[:400], "found": shown, "site": site, "urls": addresses(urls, MAX_ADDRESSES), **known})
            case _:
                raise Unusable(WRONG)
    return kept, addresses(found.get("pages"), MAX_PAGES)


def is_other_wish(question: dict[str, Any]) -> bool:
    """Nobody has to compete for this search: those who make it want something else than this site offers."""
    return OTHER_WISH in (question["missing"] or "").lower()


def _without_marks(research: dict[str, Any]) -> dict[str, Any]:
    """As the agent has given it. The workflow says next to each source where it is from; Pass works that out itself."""
    try:
        for question in research["questions"]:
            for source in question["who_answers"]:
                source.pop("in_results", None)
                source.pop("opened", None)
        for phrase in research["phrases"]:
            phrase.pop("on_site", None)  # the workflow of an earlier version still had it from the agent
    except (KeyError, TypeError, AttributeError):
        pass  # it has another form than it should have, and the schema will say so
    return research


def _by_name(said: dict[str, Any], searches: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Whether the site is found by its name, if the searches bear out what the agent says. `searches`: those that
    were not about a question of the customers.
    """
    ours = any(search["site"] for search in searches)
    holds = {"found": ours, "not_found": not ours}.get(said["status"], True)
    return said if searches and holds else None


def _place(said: str | None, live: Live, language: str) -> str | None:
    """“Ghent; the site itself names no place” is two things."""
    return "; ".join(filter(None, (live.honest(part, language) for part in re.split(r";\s*", said or "")))) or None


def read_research(
    found: dict[str, Any], address: str, texts: Sequence[dict[str, str]] = (), market: str = "", language: str = "en"
) -> dict[str, Any]:
    """The research with its searches, its pages and what Pass can tell from them. `address`: of the site.

    `texts`: all that the live site says. `market`: in the owner's words. `language`: of the report.
    """
    match found:
        case {"version": 1, "research": dict(research), "queries": int(queries), "note": None | str() as note}:
            pass
        case _:
            raise Unusable(WRONG)
    checked("research", _without_marks(research))
    live = Live(texts, [*research["market"]["place_names"], *names_in(market)])
    searches, pages = _log(found)

    opened, results = set(pages), {s["query"]: set(s["urls"]) for s in searches if s["found"]}
    with_site = {s["query"] for s in searches if s["site"]}
    log = opened.union(*results.values())
    sites = {read_address(url).site for url in log} - {""}
    site = read_address(address).site

    def known(places: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [place for place in places if read_address(place["url"]).site in sites]

    questions, taken, aside = [], set(), False
    for question in research["questions"]:
        own = [query for query in question["searches"] if query in results and query not in taken]
        if not own:
            continue  # nobody has searched for it
        if not question["main"]:
            if aside:
                continue  # one question about what the site only mentions is enough
            aside = True
        taken.update(own)
        came_up = set().union(*(results[query] for query in own))
        fitting = ANSWERS | ({"facts"} if question["intent"] == "price" else set())
        sources = [
            {**source, "in_results": source["url"] in came_up, "opened": source["url"] in opened}
            for source in question["who_answers"]
            if source["url"] in came_up | opened and source["kind"] in fitting and not is_other_wish(question)
        ]
        missing = live.honest(question["missing"], language) or None
        question = {**question, "missing": missing}
        questions.append({**question, "searches": own, "who_answers": sources, "site_in_results": not with_site.isdisjoint(own)})
    competitors = [
        {**rival, "strengths": [s for s in rival["strengths"] if s["url"] in opened]}
        for rival in known(research["competitors"])
        if not is_of(rival["url"], site)
    ]
    phrases = [{**p, "seen_at": seen} for p in research["phrases"] if (seen := [u for u in p["seen_at"] if u in log])]
    name = research["found_by_name"]
    name = {**name, "url": name["url"] if name["url"] in log else None}
    return {
        "research": {
            **research,
            "summary": live.honest(research["summary"], language),
            "market": {**research["market"], "place": _place(research["market"]["place"], live, language)},
            "found_by_name": _by_name(name, [s for s in searches if s["query"] not in taken]),
            "questions": questions,
            "competitors": competitors,
            "phrases": [{**p, "on_site": live.has(p["text"])} for p in phrases],  # Pass has looked, not the agent
            "places_to_be_listed": known(research["places_to_be_listed"]),
        },
        "searches": searches,
        "pages": pages,
        "queries": max(0, min(queries, 1000)),
        "note": note[:1000] if note else None,
    }


# --- The report ---------------------------------------------------------------------------


def read_report(found: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The commit that was read, and the report about it."""
    match found:
        case {"version": 1, "commit": str(commit), "report": dict(report)} if re.fullmatch(r"[0-9a-f]{40}", commit):
            return commit, checked("report", report)
    raise Unusable(WRONG)


def _path(name: str) -> str | None:
    """A file of the project, or None: “../../etc” is none."""
    name = name.removeprefix("./")
    parts = name.split("/")
    return name if name and "\\" not in name and not any(part in ("", ".", "..") for part in parts) else None


async def _quoted(gh: GitHubClient, commit: str, wanted: dict[str, set[str]]) -> dict[str, set[str] | None]:
    """File → those of its quotes that are in it at this commit. None: there is no such file.

    A report may name more than a hundred files, so none of them is kept.
    """
    slots = asyncio.Semaphore(AT_ONCE)

    def look(name: str, text: str) -> set[str]:
        text = line(text)
        return {quote for quote in wanted[name] if quote in text}

    async def read(name: str) -> set[str] | None:
        async with slots:
            try:
                text, sha = await gh.read_file(quote(name), ref=commit)
            except GitHubError as exc:
                if exc.status is None:  # a folder
                    return None
                raise
            return await asyncio.to_thread(look, name, text) if sha else None

    ordered = sorted(wanted)
    return dict(zip(ordered, await asyncio.gather(*map(read, ordered)), strict=True))


async def check_findings(
    gh: GitHubClient, commit: str, findings: list[dict[str, Any]], sources: set[str]
) -> list[dict[str, Any]]:
    """The findings that hold: every quote is in its file at this commit, and every source in the research.

    A place without a quote is where something is missing, so its file may have yet to be made.
    """
    wanted: dict[str, set[str]] = {}
    for place in (p for f in findings for p in f["places"]):
        if name := _path(place["file"]):
            wanted.setdefault(name, set()).add(place["quote"])
    files = await _quoted(gh, commit, wanted)
    kept = []
    for finding in findings:
        places = []
        for place in finding["places"]:
            name = _path(place["file"])
            there = files.get(name) if name else None
            if name and (place["quote"] in there if there is not None else not place["quote"]):
                places.append({"file": name, "quote": place["quote"], "exists": there is not None})
        evidence = [e for e in finding.get("evidence", []) if e["url"] in sources]
        if places and (evidence or finding["check"] != "missing_topic"):
            kept.append({**finding, "places": places, "evidence": evidence})
    return kept
