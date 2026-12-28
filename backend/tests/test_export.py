"""The report for reading: short, whatever is in it."""
import json
from datetime import datetime, timezone

import pytest

from app.geo.checks import JUDGE
from app.geo.export import NAMES, as_json, as_markdown

ENGINES = [{"id": "overview", "name": "Google AI Overview"}, {"id": "aimode", "name": "Google AI Mode"}, {"id": "chatgpt", "name": "ChatGPT"}]
DAY = "2026-01-02T10:00:00+00:00"
LONG = "Several words of a stranger\nand one more line\n\n# not a heading\n" * 5
SITES = [f"https://s{n}.example/" for n in range(20)]


def finding(number: int = 1, **changes) -> dict:
    return {
        "check": "pricing", "severity": "important", "title": f"Finding {number}", "places": [{"file": "index.html", "quote": "Best in town"}],
        "why": "Nobody can check it", "fix": "Say what is certain", "fixable_by": "agent", "ask": [], "answers": [], "state": "open",
    } | changes  # fmt: skip


def largest(number: int) -> dict:
    """All that the schema of the report allows."""
    return finding(
        number, why=LONG, fix=LONG, places=[{"file": f"pages/{n}.html", "quote": LONG} for n in range(10)],
        evidence=[{"url": url, "note": LONG} for url in SITES[:3]], ask=[LONG] * 5, answers=[LONG] * 5,
    )  # fmt: skip


def cell(question: str, engine: str, **changes) -> dict:
    return {
        "question": question, "engine": engine, "status": "absent", "asked_at": DAY, "why": None, "in_sources": False, "searched": True, "hidden": 0,
        "more_sources": 0, "cut": False, "similar": False, "names": [], "below": False, "repeats": None, "unsure": False, "text": "", "sources": [], "before": None,
    } | changes  # fmt: skip


def report(questions: int = 3, findings: list[dict] | None = None, sites: int = 2, text: str = "Word for word", rivals: int = 2) -> dict:
    asked = [{"id": f"q{n}", "text": f"Question {n}?", "by_name": False, "number": n} for n in range(1, questions)]
    asked.append({"id": f"q{questions}", "text": "Who is Cafe?", "by_name": True, "number": None})
    search = {"query": "word", "state": "found", "why": None, "approximate": False, "looked": 9, "hidden": 0, "place": None, "above": ["bean.example"]}
    results = [{"position": n, "url": url, "title": text, "snippet": text} for n, url in enumerate(SITES[:10], 1)]
    return {
        "address": "https://cafe.example/", "warning": None, "hidden": [],
        "scan": {
            "checked_at": datetime(2026, 1, 2, tzinfo=timezone.utc), "address": "https://cafe.example/", "pages": 4, "opened": [], "bots": {}, "findings": [],
            "checks": [{"check": name, "status": "passed", "note": ""} for name in NAMES],
        },
        "review": {"made_at": DAY, "commit": "a" * 40, "summary": "The prices are missing.", "findings": [finding()] if findings is None else findings},
        "research": {
            "country": "NL", "language": "en", "market_said": "", "summary": "Two cafés are named again and again.", "note": None, "sources": ["claude", "google"],
            "found_by_name": {"status": "found", "note": "Google shows the site at place 1 for “Cafe”", "url": "https://cafe.example/", "source": "google"},
            "questions": [
                {"text": q["text"], "searches": ["word"], "site_answers": "no", "missing": text, "who_answers": [], "site_in_results": False, "other_wish": False}
                for q in asked if not q["by_name"]
            ],
            "competitors": [
                {"name": f"Rival {n}", "url": url, "opened": True, "strengths": [{"text": text, "url": url}] * 5} for n, url in enumerate(SITES[:rivals])
            ],
            "phrases": [{"text": f"phrase {n}", "seen_at": [], "on_site": False} for n in range(20)],
            "places_to_be_listed": [{"name": f"List {n}", "url": url, "why": text} for n, url in enumerate(SITES[:8])],
        },
        "google": {
            "made_at": DAY, "country": "NL", "language": "en", "credits": {"known": 3, "unknown": 0},
            "searches": [{**search, "text": q["text"], "by_name": q["by_name"], "results": results} for q in asked],
        },
        "answers": {
            "id": "1", "status": "done", "asked_at": DAY, "country": "NL", "language": "en", "questions": asked, "engines": ENGINES, "names": [],
            "answers": [cell(q["id"], e["id"], text=text, sources=[{"url": url, "title": text, "cited": True} for url in SITES]) for q in asked for e in ENGINES],
            "total": {"cited": 0, "named": 0, "of": 3 * (questions - 1)}, "by_name": {"cited": 0, "named": 0, "of": 3}, "compared": None,
            "cited_sites": [{"host": f"s{n}.example", "kind": "other", "answers": 1, "questions": ["q1"], "engines": ["chatgpt"], "pages": []} for n in range(sites)],
            "cited_left_out": {"hidden": 0, "more": 0}, "credits": {"known": 27, "unknown": 0, "limit": 27}, "can_retry": False, "retry_credits": 0, "next_look": None, "stopping": False,
        },
    }  # fmt: skip


def test_the_largest_report_is_short():
    whole = report(10, [largest(n) for n in range(12)], sites=30, text=LONG, rivals=5)
    # And every word of the table has to be explained.
    whole["google"]["searches"][0] |= {"hidden": 1, "approximate": True}
    whole["google"]["searches"][1] |= {"state": "failed", "why": "It was late"}
    whole["research"]["questions"][0]["other_wish"], whole["answers"]["names"] = True, ["Cafe"]
    whole["answers"]["answers"][0] |= {"unsure": True, "similar": True, "why": "It was late"}
    whole["answers"]["answers"][1]["repeats"] = "name"
    file, everything = as_markdown(whole), as_json(whole)
    lines = file.rstrip("\n").split("\n")
    assert len(lines) <= 200 and len(everything.split("\n")) > 1000
    assert all(f"### Finding {n}" in lines for n in range(12)) and all(f"| {n} | Question {n}?" in file for n in range(1, 10))
    # What strangers have written begins nothing of its own.
    assert not [line for line in lines if line.startswith("# not")]
    assert [line for line in lines if line.startswith("## ")] == [
        "## Summary", "## Findings", "## Questions of customers", "## Sites AI cites", "## Competitors", "## Places to be listed", "## Checks of the live site · 2026-01-02",
    ]  # fmt: skip


def test_what_is_only_in_the_json():
    whole = report(text="Word for word")
    whole["research"]["competitors"], whole["research"]["places_to_be_listed"] = [], []
    file, everything = as_markdown(whole), json.loads(as_json(whole))
    for words in ("Word for word", "phrase 1", "s7.example"):
        assert words not in file, words
    assert "The full AI answers with their sources, what Google shows and what each question lacks are in the JSON file." in file
    assert everything["ai_answers"]["answers"][0]["text"] == "Word for word" and len(everything["ai_answers"]["answers"][0]["sources"]) == 20
    assert len(everything["google"]["searches"][0]["results"]) == 10 and len(everything["research"]["phrases"]) == 20


def test_every_question_is_one_line():
    whole = report()
    first, second, name = whole["google"]["searches"]
    first |= {"place": {"position": 4, "url": "https://cafe.example/menu"}}
    second |= {"hidden": 2, "approximate": True}
    name |= {"state": "failed", "why": "Olostep did not answer in time"}
    whole["research"]["questions"][1]["other_wish"] = True
    whole["answers"]["names"] = ["Cafe | Lumo"]
    one, two, three, four, *_, last = whole["answers"]["answers"]
    one |= {"status": "cited", "before": {"status": "absent", "at": DAY}}
    two |= {"status": "named", "names": ["Cafe | Lumo"], "before": {"status": "named", "at": DAY}}
    three |= {"status": "failed", "why": "The assistant did not answer"}
    four |= {"unsure": True, "similar": True}
    last |= {"repeats": "name"}
    file = as_markdown(whole)
    table = [line for line in file.split("## Sites AI cites")[0].split("\n") if line.startswith("|")]
    assert table == [
        "| # | Question | Google | Google AI Overview | Google AI Mode | ChatGPT |",
        "| --- | --- | --- | --- | --- | --- |",
        "| 1 | Question 1? | Place 4 | Cited, was: Not mentioned | Named as Cafe \\| Lumo | Failed |",
        "| 2 | Question 2? · **People want something else** | Not in the first 9, 2 unknown, approximate | Not mentioned, not certain, similar name | Not mentioned | Not mentioned |",
        "|  | By name: Who is Cafe? | Not looked up | Not mentioned | Not mentioned | Repeats your name |",
    ]
    for words in (
        "- People want something else: whoever searches for this does not look for what the site offers. Not being there is no loss.",
        "- Not looked up: Olostep did not answer in time.", "- Unknown: ", "- Approximate: ", "- Named: ", "- Repeats your name: ", "- Not certain: ",
        "- Similar name: ", "- No answer: The assistant did not answer.",
        "- Google: the site came up for 1 of 2 questions. For 1 of them people want something else.",
        "- By its name: Google shows the site at place 1 for “Cafe”. <https://cafe.example/>",
    ):  # fmt: skip
        assert words in file, words
    # And nothing is explained that is not there.
    assert "- Unknown: " not in as_markdown(report()) and "People want something else" not in as_markdown(report())


def test_the_findings_come_by_weight():
    whole = report(findings=[finding(1), finding(2, severity="nice"), finding(3, places=[{"file": f"{n}.html", "quote": ""} for n in range(5)])])
    whole["scan"]["findings"] = [finding(4, severity="blocker", places=[{"url": "https://cafe.example/x", "quote": ""}])]
    whole["scan"]["checks"][:2] = [{"check": "reachable", "status": "failed", "note": "It asks for a login"}, {"check": "search_bots", "status": "unknown", "note": ""}]
    whole["scan"]["checks"][2]["note"] = "One page was not read"
    file = as_markdown(whole)
    assert [line for line in file.split("\n") if line.startswith("### ")] == [f"### Finding {n}" for n in (4, 1, 3, 2)]
    assert "- `2.html` · 2 more in the JSON file\n" in file and "3.html" not in file and "- <https://cafe.example/x>\n" in file
    checks = file.split("## Checks of the live site")[1].split("\n")
    assert checks[2:5] == ["- Opening the site: failed · It asks for a login", "- Search crawlers: unknown", "- Passed: " + ", ".join(["noindex and nosnippet (One page was not read)", *list(NAMES.values())[3:]])]


@pytest.mark.parametrize("there, columns", [
    (("scan",), None), (("review",), None), (("research",), ["Claude’s search"]), (("google",), ["Google"]), (("answers",), [e["name"] for e in ENGINES]),
    (("research", "answers"), ["Claude’s search", *(e["name"] for e in ENGINES)]), (("scan", "google", "answers"), ["Google", *(e["name"] for e in ENGINES)]),
])  # fmt: skip
def test_a_report_that_is_not_whole(there, columns):
    whole = report()
    for part in ("scan", "review", "research", "google", "answers"):
        whole[part] = whole[part] if part in there else None
    file = as_markdown(whole)
    assert json.loads(as_json(whole))["address"] == "https://cafe.example/"
    assert ("| # |" in file) == bool(columns) and (not columns or f"| # | Question | {' | '.join(columns)} |" in file)
    assert ("Claude’s own web search" in file) == ("research" in there) and ("## Findings" in file) == bool({"scan", "review"} & set(there))
    assert "\n\n\n" not in file


def test_questions_that_were_changed_in_between():
    """Google was asked the older ones. Each is there once, with the numbers of the AI answers first."""
    whole = report()
    whole["google"]["searches"][1]["text"] = "An older question?"
    file = as_markdown(whole)
    rows = [line.split(" | ")[:3] for line in file.split("\n") if line.startswith(("| 1", "| 2", "| 3", "|  |"))]
    assert rows == [
        ["| 1", "Question 1?", "Not in the first 9"], ["| 2", "Question 2?", "–"], ["| 3", "An older question?", "Not in the first 9"], ["| ", "By name: Who is Cafe?", "Not in the first 9"],
    ]  # fmt: skip


def test_every_check_has_a_name():
    assert set(NAMES) == set(JUDGE)
