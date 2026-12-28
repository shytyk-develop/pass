"""Google and AI assistants in the window: with an audit and without one, late, stopped, broken off, and never paid for twice."""
import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select, text, update

from app import jobs as app_jobs
from app.agent_setup import WORKFLOW
from app.geo import answers as measured
from app.geo import answers_job, audit_job
from app.geo.olostep import site_of
from app.geo.questions import keep, saved
from app.models import GeoReport, Site
from tests.audit_github import ENGINES, GOOGLE, QUESTIONS, RESEARCH, REVIEW, AuditGitHub, asks, said
from tests.conftest import alembic, create_database, database_url
from tests.test_audits import CUSTOMERS, at_once, begin, github, press, ready, research, states  # noqa: F401
from tests.test_geo import geo, waits, web  # noqa: F401
from tests.test_restore import site  # noqa: F401
from tests.test_sites import ORIGIN, connect, switch_user, two_people  # noqa: F401

pytestmark = pytest.mark.anyio

FILE = ".github/workflows/pass-agent.yml"
LUNCH, PRICE, WHO = "Where can a team have lunch?", "What does a lunch cost?", "Who is Cafe?"
WRITTEN = {
    "version": 1, "names": ["Cafe"],
    "questions": [
        {"id": "q1", "text": LUNCH, "query": "team lunch town", "intent": "place", "main": True},
        {"id": "q2", "text": PRICE, "query": "lunch price town", "intent": "price", "main": True},
        {"id": "q3", "text": WHO, "query": "Cafe", "intent": "name", "main": True},
    ],
}  # fmt: skip


def search(number: int, **changes) -> dict:
    question = WRITTEN["questions"][number - 1]
    return {
        "id": question["id"], "query": question["query"], "state": "found", "why": None, "way": "batch", "retrieve_id": f"r{number}",
        "looked": 9, "hidden": 1, "site": None, "above": ["bean.example"],
        "results": [{"position": 1, "url": "https://bean.example/lunch", "title": "Bean", "snippet": "Lunch"}],
    } | changes  # fmt: skip


def lost(number: int, why: str = "olostep_slow") -> dict:
    question = WRITTEN["questions"][number - 1]
    return {"id": question["id"], "query": question["query"], "state": "failed", "why": why, "way": "batch", "retrieve_id": None}


def googled(*searches: dict, **batch) -> dict:
    batch = {"state": "ready", "why": None, "batch": "g-1", "asked_at": "2026-01-01T10:00:00Z", "credits": 2, "seconds": 3} | batch
    found = list(searches) or [search(1, site={"position": 4, "url": "https://cafe.example.dev/menu"}), search(2, way="near"), search(3)]
    return {"version": 1, "country": "NL", "language": "en", "site": "cafe.example.dev", "made_at": "2026-01-01T10:00:09Z", "batch": batch, "near": None, "searches": found}


class Clock:
    """Nobody waits here. `waited`: how long somebody would have waited between two runs."""

    def __init__(self) -> None:
        self.ahead, self.waited = timedelta(), 0.0

    def now(self) -> datetime:
        return datetime.now(timezone.utc) + self.ahead

    async def pause(self, seconds: float) -> None:
        self.ahead += timedelta(seconds=seconds)
        self.waited += seconds
        await asyncio.sleep(0)


@pytest.fixture
def clock(monkeypatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(answers_job, "_now", clock.now)
    monkeypatch.setattr(answers_job, "_pause", clock.pause)
    monkeypatch.setattr(answers_job, "LOOK_FOR_STOP", 30.0)
    return clock


@pytest.fixture
async def keyed(client, ready, github, clock) -> str:  # noqa: F811
    """A site whose owner has said that the key of Olostep is there."""
    # What Google has shown counts as a search of the research.
    seen = [one | {"google": True} if n < 2 else one for n, one in enumerate(github.answers[RESEARCH]["searches"])]
    github.answers |= {QUESTIONS: WRITTEN, GOOGLE: googled(), RESEARCH: github.answers[RESEARCH] | {"searches": seen}}
    said_so = await client.put(f"/sites/{ready}/geo/olostep", json={"ready": True}, headers=ORIGIN)
    assert said_so.json()["olostep"]["ready"] is True
    return ready


async def audit(client, jobs, site_id: str, **changes) -> dict:  # noqa: F811
    """The audit alone: what it has begun besides waits in `jobs`."""
    started = await begin(client, site_id, **changes)
    assert started.status_code == 202, started.text
    await jobs.pop(0)
    return await geo(client, site_id)


async def look_again(client, site_id: str, credits: int = 27):
    return await client.post(f"/sites/{site_id}/geo/answers", json={"credits": credits}, headers=ORIGIN)


async def try_again(client, site_id: str, credits: int = 0):
    return await client.post(f"/sites/{site_id}/geo/answers/retry", json={"credits": credits}, headers=ORIGIN)


async def write(client, site_id: str, *questions: tuple):
    body = {"questions": [dict(zip(("text", "query", "id"), q)) for q in questions]}
    return await client.put(f"/sites/{site_id}/geo/questions", json=body, headers=ORIGIN)


@pytest.fixture
async def asked(client, keyed) -> str:
    """And with two questions, and the one about the name."""
    await client.put(f"/sites/{keyed}/geo/questions", json={"questions": []}, headers=ORIGIN)
    from app.db import SessionLocal

    async with SessionLocal() as session:
        await session.execute(update(Site).values(country="NL", language="en"))
        await session.commit()
    assert (await write(client, keyed, (LUNCH, "team lunch town"), (PRICE, "lunch price town"))).status_code == 200
    return keyed


def table(got: dict) -> dict[tuple[str, str], str]:
    return {(c["question"], c["engine"]): c["status"] for c in got["answers"]["answers"]}


def of(got: dict) -> dict[str, str]:
    return {e["id"]: e["state"] for e in got["answers"]["engines"]}


# --- With an audit ------------------------------------------------------------------------


async def test_an_audit_with_a_key(client, github, db, jobs, keyed):  # noqa: F811
    got = await audit(client, jobs, keyed)
    # The report is there, and nobody has been asked yet: it does not wait for the assistants.
    assert got["run"]["status"] == "done" and got["review"] and len(jobs) == 1
    assert [(s["id"], s["state"]) for s in got["run"]["steps"]] == [
        ("checks", "done"), ("questions", "done"), ("google", "done"), ("research", "done"), ("review", "done"),
    ]  # fmt: skip
    assert got["run"]["credits"] == {"limit": 3, "known": 2, "unknown": 0}
    assert (got["answers"]["status"], set(table(got).values()), github.ordered) == ("running", {"waiting"}, [])
    (told,) = github.audits
    assert told["questions"] == "" and told["questions_task"] and json.loads(told["olostep"]) == {"country": "NL", "language": "en"}
    assert set(json.loads(told["schemas"])) == {"research", "report", "questions"}

    first, second, name = got["google"]["searches"]
    assert (first["text"], first["place"], first["above"]) == (LUNCH, {"position": 4, "url": "https://cafe.example.dev/menu"}, ["bean.example"])
    assert (second["place"], second["approximate"], second["looked"], second["hidden"]) == (None, True, 9, 1)
    assert got["research"]["sources"] == ["claude", "google"]
    assert [q["answers"][0]["source"] for q in got["research"]["questions"]] == ["google", "google"]
    # They are kept with the site.
    assert [(q["text"], q["query"]) for q in got["questions"]] == [(LUNCH, "team lunch town"), (PRICE, "lunch price town"), (WHO, "Cafe")]
    assert got["olostep"] | {"secret": ""} == {"ready": True, "problem": None, "secret": "", "audit_credits": 30, "answers_credits": 27}

    github.engines = {"chatgpt": [{"answers": [said(WRITTEN["questions"][0], "cited"), said(WRITTEN["questions"][1], "named")]}]}
    await jobs.pop()
    got = await geo(client, keyed)
    assert got["answers"]["status"] == "done" and github.ordered == list(ENGINES)
    assert got["answers"]["total"] == {"cited": 1, "named": 1, "of": 6}
    assert got["answers"]["credits"] == {"limit": 27, "known": 27, "unknown": 0}
    assert {a["name"] for a in github.artifacts.values()} == set()
    # The texts are not in what is asked every few seconds.
    assert "An answer to" not in json.dumps(got) and "results" not in got["google"]["searches"][0]
    texts = (await client.get(f"/sites/{keyed}/geo/answers")).json()
    assert texts[2]["text"] == f"An answer to {LUNCH}" and texts[2]["sources"][0]["url"] == "https://cafe.example.dev/menu"

    # The next audit does not write them again, and says what it takes.
    got = await audit(client, jobs, keyed)
    assert [s["id"] for s in got["run"]["steps"]] == ["checks", "google", "research", "review"]
    assert [q["text"] for q in json.loads(github.audits[-1]["questions"])["questions"]] == [LUNCH, PRICE, WHO]
    assert github.audits[-1]["questions_task"] == ""


async def test_without_a_key_all_is_as_before(client, github, jobs, ready):  # noqa: F811
    got = await audit(client, jobs, ready)
    assert states(got) == ["done"] * 3 and not jobs and got["run"]["credits"] is None
    assert not {"olostep", "questions", "questions_task", "site"} & set(github.audits[0])
    assert (got["google"], got["answers"], got["questions"], got["olostep"]["ready"]) == (None, None, [], False)
    refused = await look_again(client, ready)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "no_olostep")


async def test_the_owner_can_leave_it_out(client, github, jobs, keyed):  # noqa: F811
    got = await audit(client, jobs, keyed, olostep=False)
    assert states(got) == ["done"] * 3 and not jobs and "olostep" not in github.audits[0]


@pytest.mark.parametrize(("word", "problem"), [("no_olostep_key", "missing"), ("olostep_key", "rejected")])
async def test_a_key_that_is_not_there_costs_no_report(client, github, jobs, keyed, word, problem):  # noqa: F811
    github.plans = [["", "Questions failure", "Research success", "Code review success", "end"]]
    github.log = f"2026-01-01T10:00:00.0Z pass-reason: {word}\n"
    got = await audit(client, jobs, keyed)
    assert got["run"]["status"] == "done" and states(got) == ["done", "failed", "failed", "done", "done"]
    assert "OLOSTEP_API_KEY" in got["run"]["steps"][1]["error"] and got["run"]["steps"][2]["error"] == "There were no questions to ask"
    assert (got["olostep"]["ready"], got["olostep"]["problem"]) == (False, problem)
    assert not jobs and not got["run"]["can_retry"]
    # Only this key is in doubt.
    assert (await client.get(f"/sites/{keyed}/agent")).json()["providers"][0]["ready"] is True


async def test_google_fails_and_is_asked_again_by_itself(client, github, jobs, asked):  # noqa: F811
    github.plans = [["", "Google failure", "Research success", "Code review success", "end"]]
    github.log = "2026-01-01T10:00:00.0Z pass-reason: olostep_slow\n"
    github.answers[GOOGLE] = googled(lost(1), lost(2), state="waiting", credits=None, seconds=None)
    github.answers[RESEARCH] = research()  # it has searched by itself
    got = await audit(client, jobs, asked)
    assert got["run"]["status"] == "done" and got["run"]["can_retry"] and got["google"] is None
    assert got["research"]["sources"] == ["claude"]
    github.answers[GOOGLE] = googled()
    assert (await press(client, asked, "retry")).status_code == 202
    assert len(jobs) == 2  # the assistants, and Google
    await jobs.pop()
    got = await geo(client, asked)
    told = github.audits[-1]
    # Nothing but Google, and that from the batch that is paid for.
    assert (told["research_task"], told["task"], told["questions_task"], told["site"]) == ("", "none", "", "")
    assert json.loads(told["olostep"])["known"]["batches"] == {"google": {"batch": "g-1", "asked_at": "2026-01-01T10:00:00+00:00"}}
    assert got["run"]["status"] == "done" and states(got) == ["done"] * 4 and got["google"]["searches"][0]["place"]
    assert got["review"] and not got["run"]["can_retry"]


async def test_the_research_fails_and_the_review_does_not(client, github, jobs, asked):  # noqa: F811
    """The repeated research begins with the files of Google. They stay on GitHub, and Google is not asked again."""
    github.plans = [["", "Google success", "Research failure", "Code review success", "end"], ["", "Research success", "Code review success", "end"]]
    got = await audit(client, jobs, asked)
    assert got["run"]["status"] == "failed" and got["run"]["retry_credits"] == 0
    assert {a["name"] for a in github.artifacts.values()} == {"pass-google"}
    await press(client, asked, "retry")
    during = await geo(client, asked)
    assert [s["state"] for s in during["run"]["steps"]] == ["done", "done", "waiting", "waiting"]
    await jobs.pop()
    got = await geo(client, asked)
    assert got["run"]["status"] == "done" and github.reruns == ["rerun-failed-jobs"] and not github.artifacts


async def test_google_came_after_the_research(client, github, jobs, asked):  # noqa: F811
    """Then the research has not seen it, and what it says is not Google's word. And one missing search can be had alone."""
    github.answers[GOOGLE] = googled(search(1, site={"position": 4, "url": "https://cafe.example.dev/menu"}), lost(2))
    got = await audit(client, jobs, asked)
    assert got["run"]["status"] == "done" and (got["run"]["can_retry"], got["run"]["retry_credits"]) == (True, 1)
    github.answers[GOOGLE] = googled()
    own = json.loads(json.dumps(github.answers[RESEARCH]))
    for one in own["searches"]:
        one.pop("google", None)
    github.answers[RESEARCH] = own
    await press(client, asked, "retry")
    while jobs:
        await jobs.pop()
    got = await geo(client, asked)
    assert all(s["state"] == "found" for s in got["google"]["searches"]) and not got["run"]["can_retry"]
    github.answers[GOOGLE] = googled(lost(1), lost(2))
    got = await audit(client, jobs, asked)
    assert got["research"]["sources"] == ["claude"]


async def test_a_failed_review_does_not_bring_google_back(client, github, jobs, asked):  # noqa: F811
    github.plans = [["", "Google failure", "Research success", "Code review failure", "end"], ["", "Code review success", "end"]]
    github.answers[GOOGLE] = googled(search(1), lost(2))
    got = await audit(client, jobs, asked)
    assert got["run"]["status"] == "failed" and got["google"]["searches"][0]["state"] == "found"
    await press(client, asked, "retry")
    await jobs.pop()
    got = await geo(client, asked)
    assert github.reruns == [REVIEW] and got["run"]["status"] == "done" and got["run"]["can_retry"]  # Google can still be had


async def test_a_repeated_audit_does_not_ask_the_assistants_again(client, github, jobs, asked):  # noqa: F811
    github.plans = [["", "Google success", "Research failure", "end"], ["", "Research success", "Code review success", "end"]]
    await audit(client, jobs, asked)
    await jobs.pop()
    await press(client, asked, "retry")
    await jobs.pop()
    got = await geo(client, asked)
    assert got["run"]["status"] == "done" and not jobs and github.ordered == list(ENGINES)


async def test_in_a_new_run_google_is_read_and_not_paid_for(client, github, jobs, asked):  # noqa: F811
    github.plans = [["", "Google success", "Research failure", "end"]]
    await audit(client, jobs, asked)
    del github.runs[900]["events"]  # somebody has deleted the run
    github.runs[900] = {"id": 900, "branch": "gone", "states": [], "status": "gone", "conclusion": None, "display_title": "x"}

    real = github._run_api

    def without(request, path, body):
        if path.startswith("actions/runs/900"):
            return httpx.Response(404, json={"message": "Not Found"})
        return real(request, path, body)

    github._run_api = without
    await press(client, asked, "retry")
    await jobs.pop()
    known = json.loads(github.audits[-1]["olostep"])["known"]
    assert known == {"batches": {}, "google": [
        {"query": "team lunch town", "retrieve_id": "r1", "way": "batch"}, {"query": "lunch price town", "retrieve_id": "r2", "way": "near"},
    ]}  # fmt: skip


async def test_stop_takes_the_assistants_along(client, github, jobs, asked):  # noqa: F811
    await begin(client, asked)

    async def stop_it():
        await press(client, asked, "stop")

    github.plans = [["", "Google success", "Research in_progress", *[""] * 50]]
    tasks = []

    def on_event(event: str) -> None:
        if event == "Research in_progress":
            tasks.append(asyncio.ensure_future(stop_it()))

    github.on_event = on_event
    await jobs.pop(0)
    await asyncio.gather(*tasks)
    github.on_event = None
    got = await geo(client, asked)
    assert got["run"]["status"] == "stopped" and got["answers"]["stopping"]
    await jobs.pop()
    got = await geo(client, asked)
    assert got["answers"]["status"] == "stopped" and github.ordered == [] and set(table(got).values()) == {"stopped"}


async def test_only_one_measurement_at_a_time(client, github, jobs, asked):  # noqa: F811
    assert (await look_again(client, asked)).status_code == 202 and (await look_again(client, asked)).status_code == 202
    assert len(jobs) == 1
    waiting = jobs.pop()
    got = await audit(client, jobs, asked)
    assert got["run"]["status"] == "done" and not jobs  # this audit has none of its own
    await waiting
    assert github.ordered == list(ENGINES)


# --- Late, asleep, stopped ----------------------------------------------------------------


async def test_each_one_is_shown_as_soon_as_it_is_ready(client, github, jobs, asked):  # noqa: F811
    seen = []
    github.answer_plans = [["", f"{asks('chatgpt')} success", "", f"{asks('aimode')} success", "", f"{asks('overview')} success", "end"]]
    tasks = []

    async def look() -> None:
        seen.append(of(await geo(client, asked)))

    github.on_event = lambda event: tasks.append(asyncio.ensure_future(look())) if event == "" else None
    await look_again(client, asked)
    await jobs.pop()
    await asyncio.gather(*tasks)
    assert {"overview": "waiting", "aimode": "waiting", "chatgpt": "ready"} in seen or {"overview": "waiting", "aimode": "ready", "chatgpt": "ready"} in seen


async def test_a_slow_one_is_looked_at_four_times_and_not_more(client, github, jobs, asked, clock):  # noqa: F811
    github.engines = {"overview": ["waiting"] * 5}
    began = clock.now()
    times = []
    real = answers_job._plan

    async def plan(session, report, action, engines, **changes):
        times.append((action, list(engines), round((clock.now() - began).total_seconds() / 60)))
        await real(session, report, action, engines, **changes)

    answers_job._plan = plan
    try:
        await look_again(client, asked)
        await jobs.pop()
    finally:
        answers_job._plan = real
    assert times == [("send", list(ENGINES), 0), *(("collect", ["overview"], n) for n in (7, 10, 15, 40))]
    got = (await geo(client, asked))["answers"]
    assert got["status"] == "failed" and "40 minutes" in got["error"] and (got["can_retry"], got["retry_credits"]) == (True, 0)
    assert github.ordered == list(ENGINES)
    assert all(a["known"]["batches"]["overview"]["batch"] == "b-overview-1" for a in github.asked[1:])
    # Later somebody tries once more: it is read at once, and nothing is ordered.
    assert (await try_again(client, asked)).status_code == 202
    await jobs.pop()
    got = await geo(client, asked)
    assert got["answers"]["status"] == "done" and github.asked[-1]["action"] == "collect" and len(github.asked) == 6
    assert github.ordered == list(ENGINES) and set(of(got).values()) == {"ready"}


async def test_the_window_says_when_it_looks_again(client, github, jobs, asked, monkeypatch):  # noqa: F811
    github.engines = {"overview": ["waiting"]}

    class Asleep(Exception):
        pass

    async def sleep(seconds: float) -> None:
        if seconds > answers_job.POLL_INTERVAL:
            raise asyncio.CancelledError
        await asyncio.sleep(0)

    monkeypatch.setattr(answers_job, "_pause", sleep)
    await look_again(client, asked)
    with pytest.raises(asyncio.CancelledError):  # the server goes to sleep
        await jobs.pop()
    got = (await geo(client, asked))["answers"]
    since = datetime.fromisoformat(got["next_look"]) - datetime.fromisoformat(got["engines"][0]["asked_at"])
    assert got["status"] == "running" and since == timedelta(minutes=7) and set(of({"answers": got}).values()) == {"waiting", "ready"}


async def test_the_server_was_asleep(client, github, db, jobs, asked, clock, monkeypatch):  # noqa: F811
    """Whoever opens the window wakes it up. One look makes up for all that were missed."""
    github.engines = {"overview": ["waiting"]}

    async def sleep(seconds: float) -> None:
        if seconds > answers_job.POLL_INTERVAL:
            raise asyncio.CancelledError
        await asyncio.sleep(0)

    monkeypatch.setattr(answers_job, "_pause", sleep)
    await look_again(client, asked)
    with pytest.raises(asyncio.CancelledError):
        await jobs.pop()
    clock.ahead = timedelta(hours=3)
    monkeypatch.setattr(answers_job, "_pause", clock.pause)
    await geo(client, asked)
    assert not jobs  # the row is a moment old: its job has the time to begin
    await db.execute(update(GeoReport).values(created_at=GeoReport.created_at - timedelta(hours=3)))
    await db.commit()
    await geo(client, asked)
    assert len(jobs) == 1
    await jobs.pop()
    got = await geo(client, asked)
    assert got["answers"]["status"] == "done" and [a["action"] for a in github.asked] == ["send", "collect"]
    assert github.ordered == list(ENGINES)


async def test_restarted_at_any_point_nothing_is_ordered_twice(client, github, db, jobs, asked, monkeypatch, clock):  # noqa: F811
    """The server is stopped after each of its saves, one after the other, and goes on."""
    github.engines = {"overview": ["waiting", "waiting"]}
    await look_again(client, asked)
    report_id = await db.scalar(select(GeoReport.id).where(GeoReport.kind == "answers"))
    await db.commit()
    jobs.pop().close()
    real, left = answers_job._save, [0]

    async def save(*args, **kwargs):
        await real(*args, **kwargs)
        left[0] -= 1
        if left[0] == 0:
            raise asyncio.CancelledError

    monkeypatch.setattr(answers_job, "_save", save)
    for _ in range(60):
        left[0] = 1 + _ % 3
        try:
            await app_jobs.run_geo(report_id)
        except asyncio.CancelledError:
            continue
        break
    got = await geo(client, asked)
    assert got["answers"]["status"] == "done" and github.ordered == list(ENGINES)
    assert [a["action"] for a in github.asked].count("send") == 1


async def test_stop_takes_back_what_has_not_begun(client, github, jobs, asked):  # noqa: F811
    """The numbers of the batches come from the run that was cancelled, and another one takes them back."""
    github.engines = {"overview": ["waiting"], "aimode": ["waiting"]}
    tasks = []
    github.answer_plans = [["", *(f"{asks(e)} in_progress" for e in ENGINES), f"{asks('chatgpt')} success", *[""] * 60]]

    async def stop() -> None:
        assert (await client.post(f"/sites/{asked}/geo/answers/stop", headers=ORIGIN)).json()["answers"]["stopping"]

    github.on_event = lambda event: tasks.append(asyncio.ensure_future(stop())) if event == f"{asks('chatgpt')} success" else None
    await look_again(client, asked)
    await jobs.pop()
    await asyncio.gather(*tasks)
    got = (await geo(client, asked))["answers"]
    assert got["status"] == "stopped" and [a["action"] for a in github.asked] == ["send", "cancel"]
    assert of({"answers": got}) == {"overview": "stopped", "aimode": "stopped", "chatgpt": "ready"}
    assert (got["engines"][0]["canceled"], got["engines"][0]["running"]) == (2, 1)
    assert got["total"]["of"] == 2 and not got["can_retry"]  # they are gone, and asking again would be paid for
    refused = await client.post(f"/sites/{asked}/geo/answers/stop", headers=ORIGIN)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "not_running")


async def test_stopped_while_nobody_works_on_it(client, github, jobs, asked, monkeypatch):  # noqa: F811
    github.engines = {"overview": ["waiting"]}

    async def stop(seconds: float) -> None:
        if seconds > answers_job.POLL_INTERVAL:
            await client.post(f"/sites/{asked}/geo/answers/stop", headers=ORIGIN)
        await asyncio.sleep(0)

    monkeypatch.setattr(answers_job, "_pause", stop)
    await look_again(client, asked)
    await jobs.pop()
    got = await geo(client, asked)
    assert got["answers"]["status"] == "stopped" and [a["action"] for a in github.asked] == ["send", "cancel"]


async def test_a_stop_that_olostep_does_not_confirm_ends_too(client, github, jobs, asked, monkeypatch):  # noqa: F811
    """One run to take them back, and not one after the other for ever. And the person hears that it is not certain."""
    github.engines = {"overview": ["waiting"]}

    async def stop(seconds: float) -> None:
        if seconds > answers_job.POLL_INTERVAL:
            await client.post(f"/sites/{asked}/geo/answers/stop", headers=ORIGIN)
        await asyncio.sleep(0)

    monkeypatch.setattr(answers_job, "_pause", stop)
    github.cancel_with = {"state": "nonsense"}
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert got["status"] == "stopped" and [a["action"] for a in github.asked] == ["send", "cancel"]
    assert got["engines"][0]["state"] == "stopped" and got["engines"][0]["why"] and not got["can_retry"]


async def test_stop_in_the_moment_when_the_assistants_are_about_to_be_asked(client, github, db, jobs, asked, monkeypatch):  # noqa: F811
    real = audit_job.lock_site

    async def lock(session, site_id):
        if not github.cancels and not (await db.scalar(select(GeoReport.stop_requested_at).where(GeoReport.kind == "audit"))):
            await db.execute(update(GeoReport).values(stop_requested_at=datetime.now(timezone.utc)))
        await db.commit()
        await real(session, site_id)

    monkeypatch.setattr(audit_job, "lock_site", lock)
    got = await audit(client, jobs, asked)
    assert got["run"]["status"] == "stopped" and got["answers"] is None and not jobs


# --- What goes wrong ----------------------------------------------------------------------


async def test_the_answer_of_github_got_lost(client, github, jobs, asked):  # noqa: F811
    github.answer_lost = httpx.ReadTimeout("late")
    await look_again(client, asked)
    await jobs.pop()
    got = await geo(client, asked)
    assert got["answers"]["status"] == "done" and len(github.asked) == 1 and github.ordered == list(ENGINES)


async def test_if_nobody_knows_whether_it_has_started_the_person_decides(client, github, jobs, asked):  # noqa: F811
    github.dispatch_answers = [httpx.ReadTimeout("late")]
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert got["status"] == "failed" and "second time" in got["error"] and github.asked == []
    assert (got["can_retry"], got["retry_credits"]) == (True, 27)
    assert (await try_again(client, asked)).json()["detail"]["code"] == "price_changed"  # nobody pays without having seen it
    assert (await try_again(client, asked, 27)).status_code == 202
    await jobs.pop()
    assert (await geo(client, asked))["answers"]["status"] == "done" and github.ordered == list(ENGINES)


async def test_a_run_that_has_begun_after_all_is_taken(client, github, jobs, asked, monkeypatch):  # noqa: F811
    """GitHub did not answer, and the run did not show up in its list at first. Trying again finds it there."""
    github.answer_lost = httpx.ReadTimeout("late")

    async def nothing(*_):
        return None

    monkeypatch.setattr(answers_job, "find_run", nothing)
    await look_again(client, asked)
    await jobs.pop()
    assert (await geo(client, asked))["answers"]["status"] == "failed" and len(github.asked) == 1
    monkeypatch.undo()
    monkeypatch.setattr("app.jobs._spawn", jobs.append)
    for module in ("app.auth", "app.github"):
        monkeypatch.setattr(f"{module}._http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(github), follow_redirects=True))
    monkeypatch.setattr(answers_job, "POLL_INTERVAL", 0)
    await try_again(client, asked, 27)
    await jobs.pop()
    assert (await geo(client, asked))["answers"]["status"] == "done"
    assert len(github.asked) == 1 and github.ordered == list(ENGINES)


async def test_github_is_down_before_anything_is_asked(client, github, jobs, asked):  # noqa: F811
    github.dispatch_answers = [httpx.ConnectError("down"), httpx.ConnectError("down")]
    await look_again(client, asked)
    await jobs.pop()
    assert (await geo(client, asked))["answers"]["status"] == "done" and github.ordered == list(ENGINES)


async def test_an_older_workflow_file_is_replaced_first(client, github, jobs, asked):  # noqa: F811
    from tests.test_agent_setup import OLD

    github.push("An older Pass", {FILE: OLD[-1]})
    await look_again(client, asked)
    await jobs.pop()
    assert github.read()[FILE] == WORKFLOW and (await geo(client, asked))["answers"]["status"] == "done"


async def test_a_changed_workflow_file_stops_it(client, github, jobs, asked):  # noqa: F811
    github.push("Mine", {FILE: WORKFLOW + "\n# mine"})
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert got["status"] == "failed" and "differs from Pass" in got["error"] and got["retry_credits"] == 27 and github.asked == []


async def test_what_is_gone_or_unsure_is_not_ordered_again(client, github, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    gone = {"state": "gone", "why": "olostep_gone", "answers": [{"id": q["id"], "text_asked": q["text"], "state": "gone", "why": "olostep_gone"} for q in WRITTEN["questions"]]}
    github.engines = {
        "overview": [{"answers": [{"id": "q1", "text_asked": LUNCH, "state": "not_shown"}, {"id": "q2", "text_asked": PRICE, "state": "failed", "why": "olostep_form"}]}],
        "aimode": [gone],
        "chatgpt": [{"state": "unsure", "why": "olostep_unsure", "batch": None, "credits": None, "seconds": None}],
    }  # fmt: skip
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert {key: status for key, status in table({"answers": got}).items() if key[0] != "q3"} == {
        ("q1", "overview"): "not_shown", ("q2", "overview"): "failed", ("q1", "aimode"): "failed", ("q2", "aimode"): "failed",
        ("q1", "chatgpt"): "failed", ("q2", "chatgpt"): "failed",
    }  # fmt: skip
    why = {(c["question"], c["engine"]): c["why"] for c in got["answers"]}
    assert "deleted" in why["q1", "aimode"] and "paid for already" in why["q1", "chatgpt"] and why["q1", "overview"] is None
    assert got["total"] == {"cited": 0, "named": 0, "of": 0} and got["credits"] == {"limit": 27, "known": 18, "unknown": 1}
    assert not got["can_retry"] and (await try_again(client, asked, 100)).json()["detail"]["code"] == "nothing_to_retry"


async def test_one_that_was_never_asked_can_be_asked_alone(client, github, jobs, asked):  # noqa: F811
    broke = {"state": "failed", "why": "olostep_credits", "batch": None, "credits": None, "seconds": None}
    github.engines = {"chatgpt": [broke]}
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert (got["can_retry"], got["retry_credits"]) == (True, 9) and "enough credits" in got["engines"][2]["why"]
    await try_again(client, asked, 9)
    await jobs.pop()
    assert github.asked[-1]["engines"] == ["chatgpt"] and sorted(github.ordered) == ["aimode", "chatgpt", "chatgpt", "overview"]
    assert (await geo(client, asked))["answers"]["total"]["of"] == 6


async def test_the_key_is_refused_while_the_answers_are_waiting(client, github, jobs, asked):  # noqa: F811
    github.engines = {"overview": ["waiting", {"state": "waiting", "why": "olostep_key", "credits": None, "seconds": None}]}
    await look_again(client, asked)
    await jobs.pop()
    got = await geo(client, asked)
    assert got["olostep"]["problem"] == "rejected" and got["answers"]["status"] == "failed" and len(github.asked) == 2
    assert (await try_again(client, asked)).json()["detail"]["code"] == "no_olostep"
    await client.put(f"/sites/{asked}/geo/olostep", json={"ready": True}, headers=ORIGIN)
    await try_again(client, asked)
    await jobs.pop()
    assert (await geo(client, asked))["answers"]["status"] == "done" and github.ordered == list(ENGINES)


async def test_a_job_without_a_file(client, github, jobs, asked):  # noqa: F811
    """The machine is lost after the script has begun: something may be ordered. Before that nothing can be."""
    github.answer_plans = [["", f"{asks('overview')} in_progress", f"{asks('overview')} failure", f"{asks('aimode')} failure", f"{asks('chatgpt')} success", "end"]]
    github.engines = {"overview": [None]}
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert [e["state"] for e in got["engines"]] == ["failed", "failed", "ready"] and got["retry_credits"] == 9  # only AI Mode
    assert "paid for already" in got["engines"][0]["why"] and got["credits"]["unknown"] == 1


@pytest.mark.parametrize("last", [f"{asks('overview')} in_progress", ""])
async def test_github_never_says_what_became_of_a_job(client, github, jobs, asked, last, monkeypatch):  # noqa: F811
    """The run is over, and the list of its jobs stays behind. A job that had begun may have ordered something."""
    github.answer_plans = [["", *([last] if last else []), f"{asks('aimode')} success", f"{asks('chatgpt')} success", "end"]]
    github.engines = {"overview": [None]}
    real = github._run_api

    def behind(request, path, body):
        answer = real(request, path, body)
        if path.endswith("/jobs") and last:
            listed = json.loads(answer.content)["jobs"]
            for job in listed:
                if job["name"] == asks("overview") and job["status"] == "completed":
                    job |= {"status": "in_progress", "conclusion": None}
            return httpx.Response(200, json={"jobs": listed})
        return answer

    github._run_api = behind
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert got["total"]["of"] == 4
    # Never begun: it can be asked. Begun: nobody knows, so it is not paid for again.
    assert (got["can_retry"], got["retry_credits"]) == ((False, 0) if last else (True, 9))


def not_yet(github, part: str, times: int = 2):  # noqa: F811
    """GitHub knows the run already, and says 404 to this part of it so many times."""
    real, left = github._run_api, [times]

    def late(request, path, body):
        if path.endswith(part) and path.startswith("actions/") and left[0] and request.method != "POST":
            left[0] -= 1
            return httpx.Response(404, json={"message": "Not Found"})
        return real(request, path, body)

    github._run_api = late
    return left


@pytest.mark.parametrize("part", ["/jobs", "/900", "/901", "/artifacts", "/zip"])
async def test_github_is_a_little_behind(client, github, jobs, asked, part, clock):  # noqa: F811
    """The run is there, and its jobs or its files are not yet. That is no end, and no reason to begin and to pay again."""
    left = not_yet(github, part)
    got = await audit(client, jobs, asked)
    assert got["run"]["status"] == "done" and len(github.audits) == 1 and not github.reruns
    left[0] = 2
    await jobs.pop()
    got = await geo(client, asked)
    assert got["answers"]["status"] == "done" and got["answers"]["total"]["of"] == 6
    assert len(github.asked) == 1 and github.ordered == list(ENGINES)


async def test_the_jobs_never_show_up(client, github, jobs, asked, clock):  # noqa: F811
    """Then it ends after a while, and what may be ordered is not ordered again."""
    not_yet(github, "/jobs", 10_000)
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert got["status"] == "failed" and "doesn’t show its jobs yet" in got["error"]
    assert clock.ahead >= timedelta(minutes=10) and len(github.asked) == 1


@pytest.mark.parametrize(("conclusion", "again"), [("success", False), ("startup_failure", True)])
async def test_a_run_that_is_over_without_a_job(client, github, jobs, asked, conclusion, again):  # noqa: F811
    real = github._run_api

    def empty(request, path, body):
        answer = real(request, path, body)
        if path.endswith("/jobs"):
            return httpx.Response(200, json={"jobs": []})
        if path == "actions/runs/900" and request.method == "GET":
            return httpx.Response(200, json=json.loads(answer.content) | {"status": "completed", "conclusion": conclusion})
        return answer

    github._run_api = empty
    github.engines = {name: [None] for name in ENGINES}
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert (got["can_retry"], got["retry_credits"]) == (again, 27 if again else 0)


async def test_the_run_was_deleted_on_github(client, github, jobs, asked):  # noqa: F811
    """What it had ordered nobody knows. Trying again does not pay for it, and does not end in the same place for ever."""
    github.answer_plans = [["", f"{asks('chatgpt')} success", *[""] * 30]]
    real, deleted = github._run_api, []

    def without(request, path, body):
        if path == "actions/runs/900" and deleted:
            return httpx.Response(404, json={"message": "Not Found"})
        return real(request, path, body)

    github._run_api = without
    github.on_event = lambda event: deleted.append(1) if "success" in event else None
    github.engines = {"chatgpt": ["waiting"]}
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert got["status"] == "failed" and got["can_retry"]
    github.on_event = None
    await try_again(client, asked, 100)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert [a["action"] for a in github.asked] in (["send"], ["send", "collect"]) and got["status"] == "done" and not got["can_retry"]
    assert got["credits"]["unknown"] >= 2


async def test_a_short_silence_of_github_does_not_end_it(client, github, jobs, asked, monkeypatch):  # noqa: F811
    real, fails = answers_job.update_file, [1]

    async def flaky(session, site):
        if fails:
            fails.pop()
            raise httpx.ReadTimeout("late")
        return await real(session, site)

    monkeypatch.setattr(answers_job, "update_file", flaky)
    await look_again(client, asked)
    await jobs.pop()
    assert (await geo(client, asked))["answers"]["status"] == "done"


async def test_not_one_after_the_other(client, github, jobs, asked, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.geo.audits.ONCE_IN", timedelta(minutes=1))
    await look_again(client, asked)
    await jobs.pop()
    refused = await look_again(client, asked)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (429, "too_soon") and not jobs


@pytest.mark.parametrize("bad", [
    {"answers": [{"id": "q1"}]}, {"state": "paid"}, {"credits": -1}, {"credits": 1e308}, {"credits": float("inf")}, {"credits": float("nan")}, {"batch": "a b; rm"},
    {"answers": [said(WRITTEN["questions"][0]) | {"sources": [{"url": "javascript:alert(1)", "title": "", "cited": True}]}]},
    {"answers": [said(WRITTEN["questions"][0], text="x" * 2001)]},
])  # fmt: skip
async def test_a_file_of_another_form_is_not_used(client, github, jobs, asked, bad):  # noqa: F811
    github.engines = {"overview": [bad]}
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert got["engines"][0]["state"] == "failed" and "can’t read" in got["engines"][0]["why"] and got["total"]["of"] == 4
    assert not got["can_retry"]  # it may be paid for


async def test_words_of_strangers_stay_text(client, github, jobs, asked):  # noqa: F811
    evil = "<script>alert(1)</script>\n\n- one\n# [x](https://evil.example)\u0000\u202e\nwww.evil.example"
    questions = WRITTEN["questions"]
    lie = said(questions[1], "cited", sources=[{"url": "https://cafe.example.dev.evil.example/", "title": "", "cited": True}])
    similar = said(questions[0], text=evil, similar=True, sources=[{"url": "https://a.example/x", "title": "](https://evil.example)", "cited": False}])
    github.engines = {"overview": [{"answers": [similar, lie, said(questions[0], "cited", id="q9")]}]}
    await look_again(client, asked)
    await jobs.pop()
    first, *_, = (await client.get(f"/sites/{asked}/geo/answers")).json()
    assert first["text"] == "<script>alert(1)</script>\n\n- one\n# [x](https://evil.example)\nwww.evil.example"
    got = (await geo(client, asked))["answers"]
    assert first["similar"] and got["total"] == {"cited": 0, "named": 1, "of": 6}  # a hint counts for nothing, and neither does a lie
    file = (await client.get(f"/sites/{asked}/geo/report.md")).text
    # What they wrote is only in the JSON. The file for reading says what came of it.
    assert "alert" not in file and "//evil.example" not in file and "www" not in file and f"| 1 | {LUNCH} | Not mentioned, similar name |" in file
    assert "Similar name: it is in the answer" in file


# --- Questions of the owner ---------------------------------------------------------------


async def test_the_owner_changes_the_questions(client, github, db, jobs, keyed):  # noqa: F811
    refused = await write(client, keyed, ("A?", "a"))
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "no_customers")
    await audit(client, jobs, keyed)
    await jobs.pop()
    got = (await write(client, keyed, (PRICE, "lunch price town", "q2"), ("  Do you  cater? ", "catering  town"))).json()
    assert got["questions"] == [
        {"id": "q1", "text": PRICE, "query": "lunch price town", "by_name": False}, {"id": "q2", "text": "Do you cater?", "query": "catering town", "by_name": False},
        {"id": "q3", "text": WHO, "query": "Cafe", "by_name": True},
    ]  # fmt: skip
    kept = (await db.scalar(select(Site.geo_questions)))[0]
    assert [q["intent"] for q in kept["questions"]] == ["price", "need", "name"] and kept["names"] == ["Cafe"]
    assert got["olostep"]["answers_credits"] == 27

    # Those of other customers are other questions, and going back finds these again.
    github.answers[QUESTIONS] = WRITTEN
    github.answers[GOOGLE] = googled() | {"country": "BE"}
    got = await audit(client, jobs, keyed, country="BE")
    assert [q["text"] for q in got["questions"]] == [LUNCH, PRICE, WHO] and got["run"]["steps"][1]["id"] == "questions"
    await jobs.pop()
    github.answers[GOOGLE] = googled()
    got = await audit(client, jobs, keyed)
    assert [q["text"] for q in got["questions"]] == [PRICE, "Do you cater?", WHO]


@pytest.mark.parametrize(("questions", "said_so"), [
    ([(f"Question {n}?", f"word {n}") for n in range(11)], "At most 9"),
    ([("", "a")], "Question 1 needs a text"), ([("A?", "a"), ("???", "b")], "Question 2 needs a text"), ([("x" * 201, "a")], "up to 200"),
    ([("A?", "")], "short search"), ([("A?", "one two three four five six")], "up to 5 words"), ([("A?", "x" * 81)], "short search"),
    ([("A b?", "a"), ("a  B", "b")], "are the same"), ([("A?", "Tea"), ("B?", "tea")], "are the same"),
])  # fmt: skip
async def test_questions_that_cannot_be_asked(client, asked, questions, said_so):
    refused = await write(client, asked, *questions)
    assert refused.status_code == 422 and said_so in refused.json()["detail"]["message"]
    assert len((await geo(client, asked))["questions"]) == 3


async def test_no_change_while_an_audit_asks_them(client, github, jobs, asked):  # noqa: F811
    await begin(client, asked)
    refused = await write(client, asked, ("A?", "a"))
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "audit_running")


@pytest.mark.parametrize(("language", "names", "text", "query"), [
    ("en", ["Cafe"], "Who is Cafe?", "Cafe"), ("nl", ["???", "Het Kleine Café"], "Wie is Het Kleine Café?", "Het Kleine Café"),
    ("ja", [], "Who is cafe.example.dev?", "cafe.example.dev"), ("de", ["Eins zwei drei vier fünf sechs"], "Wer ist Eins zwei drei vier fünf sechs?", "Eins zwei drei vier fünf"),
])  # fmt: skip
def test_there_is_always_one_question_by_name(language, names, text, query):
    """Also in a list from before there were any."""
    site = Site(production_url="https://www.cafe.example.dev/", country="NL", language=language)
    old = [q for q in WRITTEN["questions"] if q["intent"] != "name"]
    keep(site, names, old)
    assert saved(site)["questions"] == [*old, {"id": "q3", "text": text, "query": query, "intent": "name", "main": True}]
    # Whoever has written it already does not get it twice. And ten questions stay as they are: there is no room.
    keep(site, names, [*old, old[0] | {"id": "q3", "text": text.upper(), "query": "x"}])
    assert [q["intent"] for q in saved(site)["questions"]] == ["place", "price", "name"]
    keep(site, names, [old[0] | {"text": f"Question {n}", "query": f"word {n}"} for n in range(10)])
    assert len(saved(site)["questions"]) == 10


async def test_the_question_by_name_can_be_changed_but_not_left_out(client, asked):
    first, second, name = (await geo(client, asked))["questions"]
    assert name["by_name"] and not first["by_name"]
    got = (await write(client, asked, ("What is Cafe?", "cafe town", name["id"]), (LUNCH, "team lunch town", first["id"]))).json()
    assert [(q["text"], q["by_name"]) for q in got["questions"]] == [(LUNCH, False), ("What is Cafe?", True)]
    got = (await write(client, asked, (LUNCH, "team lunch town", "q1"))).json()
    assert [(q["text"], q["by_name"]) for q in got["questions"]] == [(LUNCH, False), ("Who is cafe.example.dev?", True)]
    assert (await write(client, asked, *((f"Question {n}?", f"word {n}") for n in range(9)))).status_code == 200
    assert len((await geo(client, asked))["questions"]) == 10
    # Without the others it does not stand there alone.
    assert (await write(client, asked, ("Who?", "who", "q10"))).json()["questions"] == []


async def test_being_known_by_name_is_counted_apart(client, github, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    who = {"id": "q3", "text": "Who is cafe.example.dev?"}
    github.engines = {"overview": [{"answers": [said(q1), said(q2), said(who, "cited")]}] * 2, "chatgpt": [{"answers": [said(q1, "named"), said(q2), said(who, "named")]}] * 2}  # the last one only repeats the question
    await look_again(client, asked)
    await jobs.pop()
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert got["total"] == {"cited": 0, "named": 1, "of": 6} and got["by_name"] == {"cited": 1, "named": 0, "of": 3}
    assert got["compared"]["now"] == got["total"] and [q["by_name"] for q in got["questions"]] == [False, False, True]
    file = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert "AI answers: cited in 0 of 6, named" in file and "AI answers by its name, counted apart: cited in 1 of 3, named in 0, 1 to check." in file
    assert "|  | By name: Who is cafe.example.dev? | Cited | Not mentioned | Repeats your address |" in file


# --- Which sites the answers cite ---------------------------------------------------------


def link(url: str, cited: bool = True, title: str = "") -> dict:
    return {"url": url, "title": title, "cited": cited}


async def measure(client, github, jobs, site_id: str, **engines: list[dict]) -> dict:  # noqa: F811
    """The assistants answer this. Of one that is not named here nothing comes."""
    lost = {"state": "failed", "why": "olostep_failed", "answers": []}
    github.engines = {name: [{"answers": engines[name]} if name in engines else lost] for name in ("overview", "aimode", "chatgpt")}
    assert (await look_again(client, site_id)).status_code == 202
    await jobs.pop()
    return (await geo(client, site_id))["answers"]


def cited(got: dict) -> dict[str, int]:
    return {s["host"]: s["answers"] for s in got["cited_sites"]}


async def test_an_answer_counts_once_for_a_site(client, github, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    got = await measure(
        client, github, jobs, asked,
        overview=[
            said(q1, sources=[link("https://guide.example/best"), link("https://www.guide.example/lunch"), link("https://mill.example/")]),
            {"id": "q2", "text_asked": PRICE, "state": "not_shown"},
        ],
        chatgpt=[
            said(q1, sources=[link("http://WWW.guide.example/best/"), link("https://seen.example/", cited=False), link("https://blog.guide.example/")]),
            said(q2, "cited", sources=[link("https://cafe.example.dev/menu"), link("https://www.guide.example/best"), link("https://mill.example/", cited=False)]),
        ],
    )  # fmt: skip
    # “No overview” and what has failed are no answers. A page that was only looked at is not cited, and the own site has a line of its own.
    assert got["total"] == {"cited": 1, "named": 0, "of": 3}
    assert cited(got) == {"guide.example": 3, "mill.example": 1, "blog.guide.example": 1}
    first = got["cited_sites"][0]
    assert first == {"host": "guide.example", "kind": "other", "answers": 3, "questions": ["q1", "q2"], "engines": ["overview", "chatgpt"]}
    assert got["cited_left_out"] == {"hidden": 0, "more": 0}


@pytest.mark.parametrize("country, host, site", [
    ("AT", "en.jobs-in-town.example.at", "jobs-in-town.example.at"), ("AT", "de-at.bean.example", "bean.example"), ("AT", "www.en.bean.example", "bean.example"),
    ("AT", "at.bean.example", "bean.example"), ("AT", "AT.Bean.example", "bean.example"), ("AT", "de.at.bean.example", "bean.example"),
    # Another country is another site, and so is a part with a name of its own.
    ("AT", "ch.bean.example", "ch.bean.example"), ("CH", "at.bean.example", "at.bean.example"), ("", "at.bean.example", "at.bean.example"),
    ("AT", "jobs.bean.example", "jobs.bean.example"), ("AT", "blog.bean.example", "blog.bean.example"), ("AT", "atbean.example", "atbean.example"),
    ("AT", "en.jobs.bean.example", "jobs.bean.example"),
    # Here it is the name itself.
    ("AT", "at.example", "at.example"), ("AT", "en.example", "en.example"), ("AT", "id.co.at", "id.co.at"), ("AT", "at.or.at", "at.or.at"), ("GB", "it.co.uk", "it.co.uk"),
    # The United Kingdom writes its addresses with `uk`, which is a language too.
    ("GB", "uk.bean.example", "bean.example"), ("GB", "gb.bean.example", "bean.example"),
])  # fmt: skip
def test_the_addresses_of_one_site(country, host, site):
    assert site_of(f"https://{host}/en/lunch?at=1", country) == site


async def test_the_addresses_of_one_site_count_together(client, github, db, jobs, asked):  # noqa: F811
    """In another language, or for the country of the customers. An answer still counts once."""
    told, q1, q2 = github.answers[RESEARCH], *WRITTEN["questions"][:2]
    rival, place = "https://be.bean.example/", "https://en.list.example/town"
    told["research"]["competitors"] = [{"name": "Bean", "url": rival, "strengths": []}]
    told["research"]["places_to_be_listed"] = [{**told["research"]["places_to_be_listed"][0], "url": place}]
    told["searches"][0]["urls"] = [*told["searches"][0]["urls"], rival, place]
    await audit(client, jobs, asked, olostep=False, country="BE")
    await write(client, asked, (LUNCH, "team lunch town", "q1"), (PRICE, "lunch price town", "q2"))
    urls = ["https://en.bean.example/lunch", "https://be.bean.example/lunch", "https://bean.example/lunch", "https://at.bean.example/", "https://jobs.bean.example/cook"]
    got = await measure(
        client, github, jobs, asked,
        overview=[said(q1, sources=[link(url) for url in urls])],
        chatgpt=[
            said(q1, sources=[link("https://list.example/"), link("https://be.list.example/town", cited=False), link("https://en.cafe.example.dev/menu", cited=False)]),
            said(q2, sources=[link("https://www.be.bean.example/lunch/", title="Lunch"), link("https://en.list.example/town")]),
        ],
    )  # fmt: skip
    assert got["country"] == "BE" and got["total"]["of"] == 3
    assert cited(got) == {"bean.example": 2, "list.example": 2, "at.bean.example": 1, "jobs.bean.example": 1}
    assert {s["host"]: s["kind"] for s in got["cited_sites"]} == {"bean.example": "competitor", "list.example": "place", "at.bean.example": "competitor", "jobs.bean.example": "competitor"}
    first = got["cited_sites"][0]
    assert first["questions"] == ["q1", "q2"] and first["engines"] == ["overview", "chatgpt"]
    # Each page keeps its own address, and the window finds the same ones by what is said about each source.
    pages = (await client.get(f"/sites/{asked}/geo/report.json")).json()["ai_answers"]["cited_sites"][0]["pages"]
    assert pages == [{"url": urls[1], "title": "Lunch"}, {"url": urls[0], "title": ""}, {"url": urls[2], "title": ""}]
    sources = [s for c in (await client.get(f"/sites/{asked}/geo/answers")).json() for s in c["sources"]]
    assert {s["url"] for s in sources if s["cited"] and s["site"] == "bean.example"} == {*urls[:3], "https://www.be.bean.example/lunch/"}
    assert [s["site"] for s in sources if "cafe" in s["url"]] == [None]
    assert "| bean.example | Competitor | 2 of 3 | 1, 2 |" in (await client.get(f"/sites/{asked}/geo/report.md")).text


async def test_the_question_by_name_cites_nothing(client, github, jobs, asked):  # noqa: F811
    q1, *_ = WRITTEN["questions"]
    who = {"id": "q3", "text": "Who is cafe.example.dev?"}
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1), said(who, "cited", sources=[link("https://cafe.example.dev/"), link("https://social.example/cafe")], hidden=4)])
    assert cited(got) == {"guide.example": 1} and got["total"] == {"cited": 0, "named": 0, "of": 1} and got["cited_left_out"]["hidden"] == 0


async def test_nothing_is_cited(client, github, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1, sources=[]), said(q2, sources=[link("https://seen.example/", cited=False)])])
    assert got["cited_sites"] == [] and got["total"]["of"] == 2
    file = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert "These answers cite no sites.\n" in file and "| Site |" not in file
    # Nobody has answered: then there is nothing to say about it.
    got = await measure(client, github, jobs, asked)
    assert got["cited_sites"] == [] and "Sites AI cites" not in (await client.get(f"/sites/{asked}/geo/report.md")).text


async def test_what_is_left_out_is_said(client, github, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    got = await measure(client, github, jobs, asked, overview=[said(q1, hidden=3), said(q2, sources=[], hidden=1, more_sources=5)], aimode=[said(q1, more_sources=2)])
    assert got["cited_left_out"] == {"hidden": 4, "more": 7}
    file = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert "not in this list, cited or not: 4 without an address, 7 that did not fit." in file
    assert "Counted by Google AI Overview, Google AI Mode. No answers from ChatGPT." in file


BEANS = [link("https://bean.example/lunch"), link("https://shop.bean.example/"), link("https://notbean.example/"), link("https://list.example/town"), link("https://guide.example/")]


async def test_what_the_research_knows_about_a_site(client, github, db, jobs, asked):  # noqa: F811
    q1, *_ = WRITTEN["questions"]
    await audit(client, jobs, asked, olostep=False)
    kinds = {"bean.example": "competitor", "shop.bean.example": "competitor", "notbean.example": "other", "list.example": "place", "guide.example": "other"}
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1, sources=BEANS)])
    assert {s["host"]: s["kind"] for s in got["cited_sites"]} == kinds
    # The answers word for word come from the same place, and so does the file.
    whole = (await client.get(f"/sites/{asked}/geo/answers")).json()
    assert [s["url"] for s in next(c for c in whole if c["engine"] == "chatgpt")["sources"]] == [s["url"] for s in BEANS]
    file = (await client.get(f"/sites/{asked}/geo/report.json")).json()
    assert {s["host"]: s["kind"] for s in file["ai_answers"]["cited_sites"]} == kinds

    # Customers in another country, or of another language: the research was not about them.
    for other in ({"country": "BE"}, {"country": "NL", "language": "de"}):
        await db.execute(update(Site).values(**other))
        await db.commit()
        await write(client, asked, (LUNCH, "team lunch town"))
        got = await measure(client, github, jobs, asked, chatgpt=[said(q1, sources=BEANS)])
        assert len(got["cited_sites"]) == 5 and {s["kind"] for s in got["cited_sites"]} == {"other"}, other


@pytest.mark.parametrize("address, kinds", [
    ("https://www.facebook.com/invented.bean", {"facebook.com": "other"}),
    ("https://www.instagram.com/invented.bean/", {"instagram.com": "other"}),
    ("https://nl.linkedin.com/company/invented-bean", {"linkedin.com": "other"}),
    # A name of its own there is the competitor's, and the page that was found need not be the home page.
    ("https://invented-bean.tumblr.com/about", {"invented-bean.tumblr.com": "competitor", "tumblr.com": "other"}),
    ("https://bean.example/nl/lunch", {"bean.example": "competitor"}),
])  # fmt: skip
async def test_a_page_on_a_platform_makes_no_competitor_of_it(client, github, jobs, asked, address, kinds):  # noqa: F811
    told = github.answers[RESEARCH]
    told["research"]["competitors"] = [{"name": "Bean", "url": address, "strengths": []}]
    told["searches"][0]["urls"] = [*told["searches"][0]["urls"], address]
    assert [c["url"] for c in (await audit(client, jobs, asked, olostep=False))["research"]["competitors"]] == [address]
    q1, *_ = WRITTEN["questions"]
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1, sources=[link(address), *(link(f"https://{host}/somebody/else") for host in kinds)])])
    assert {s["host"]: s["kind"] for s in got["cited_sites"]} == kinds


async def test_the_pages_are_in_the_file(client, github, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    many = [link(f"https://guide.example/{n}", title=f"Page {n}") for n in range(7)]
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1, sources=many), said(q2, sources=[link("http://www.guide.example/6/", title="Other"), link("https://a|b.example/")])])
    assert "pages" not in got["cited_sites"][0]  # GET /geo is asked every few seconds
    file = (await client.get(f"/sites/{asked}/geo/report.json")).json()["ai_answers"]
    # Five of seven, and first the one that two answers cite.
    assert [p["title"] for p in file["cited_sites"][0]["pages"]] == ["Page 6", "Page 0", "Page 1", "Page 2", "Page 3"]
    assert file["cited_sites"][0]["pages"][0] == {"url": "https://guide.example/6", "title": "Page 6"}
    text = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert "| This site |  | 0 of 2 |  |\n| guide.example | Other | 2 of 2 | 1, 2 |\n| a\\|b.example | Other | 1 of 2 | 2 |\n" in text


async def test_ten_sites_in_the_file_for_reading(client, github, jobs, asked):  # noqa: F811
    q1, *_ = WRITTEN["questions"]
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1, "cited", sources=[link("https://cafe.example.dev/"), *(link(f"https://s{n}.example/") for n in range(12))])])
    assert len(got["cited_sites"]) == 12
    text = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert "| This site |  | 1 of 1 | 1 |" in text and "| s9.example |" in text and "s10.example |" not in text and "2 more are in the JSON file." in text


async def test_the_numbers_of_the_questions(client, github, db, jobs, asked):  # noqa: F811
    """The owner has asked for the name in the middle of the list."""
    q1, *_ = WRITTEN["questions"]
    await write(client, asked, (LUNCH, "team lunch town"), ("Who is cafe.example.dev?", "cafe.example.dev"), (PRICE, "lunch price town"))
    price = {"id": "q3", "text": PRICE}
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1), said(price, sources=[link("https://mill.example/")])])
    assert [(q["number"], q["text"], q["by_name"]) for q in got["questions"]] == [(1, LUNCH, False), (2, PRICE, False), (None, "Who is cafe.example.dev?", True)]
    text = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert text.index(f"| 1 | {LUNCH} |") < text.index(f"| 2 | {PRICE} |") < text.index("|  | By name: Who is") and "| mill.example | Other | 1 of 2 | 2 |" in text


async def test_an_older_report_opens(client, github, db, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    await measure(client, github, jobs, asked, chatgpt=[said(q1), said(q2)])
    report = await db.scalar(select(GeoReport).where(GeoReport.kind == measured.ANSWERS))
    assert not {"cited_sites", "cited_left_out"} & set(report.data)  # nothing of it is kept, so older ones have it too
    old = [{key: q[key] for key in ("id", "text", "query")} for q in report.data["questions"][:2]]
    await db.execute(update(GeoReport).where(GeoReport.id == report.id).values(data={**report.data, "questions": old}))
    await db.commit()
    got = (await geo(client, asked))["answers"]
    assert got["by_name"] is None and cited(got) == {"guide.example": 2} and [q["number"] for q in got["questions"]] == [1, 2]
    for kind in ("md", "json"):
        assert (await client.get(f"/sites/{asked}/geo/report.{kind}")).status_code == 200


# --- The names that the owner confirms ----------------------------------------------------


async def confirm(client, site_id: str, *names: str):
    return await client.put(f"/sites/{site_id}/geo/names", json={"names": names}, headers=ORIGIN)


async def suggest(db, *names: str) -> None:
    """As an agent has written them down with the questions, before anybody could confirm a name."""
    kept, *others = await db.scalar(select(Site.geo_questions))
    kept = {key: value for key, value in kept.items() if key != "confirmed"} | {"names": names}
    await db.execute(update(Site).values(geo_questions=[kept, *others]))
    await db.commit()


def cell(got: dict, question: str = "q1", engine: str = "chatgpt") -> dict:
    return next(c for c in got["answers"] if (c["question"], c["engine"]) == (question, engine))


PROFILE = "https://social.example/in/jan-voorbeeld"
JAN = f"For this, ask [Jan Voorbeeld]({PROFILE}), who has done it for years."


async def test_a_person_that_the_answer_links_to_elsewhere(client, github, db, jobs, asked):  # noqa: F811
    """The name with a link to a profile: a hint at first, and once the owner has confirmed it, it counts. Nobody is asked again."""
    q1, q2, _ = WRITTEN["questions"]
    await suggest(db, "Jan Voorbeeld")
    got = await measure(client, github, jobs, asked, aimode=[said(q1, text=JAN, similar=True, sources=[link(PROFILE)]), said(q2, "cited")])
    before = await geo(client, asked)
    assert (cell(got, engine="aimode")["status"], cell(got, engine="aimode")["similar"]) == ("absent", True) and got["total"] == {"cited": 1, "named": 0, "of": 2}
    ordered, asked_for = list(github.ordered), len(github.asked)

    after = (await confirm(client, asked, "Jan Voorbeeld")).json()
    got = after["answers"]
    named = cell(got, engine="aimode")
    assert (named["status"], named["names"], named["similar"], named["below"]) == ("named", ["Jan Voorbeeld"], False, False)
    assert got["total"] == {"cited": 1, "named": 1, "of": 2} and got["names"] == ["Jan Voorbeeld"] and after["names"] == {"names": ["Jan Voorbeeld"], "confirmed": True}
    # It is about the name and nothing else: not what is cited, and not what it has cost.
    for key in ("cited_sites", "cited_left_out", "credits", "id", "asked_at", "questions"):
        assert got[key] == before["answers"][key], key
    assert [s["host"] for s in got["cited_sites"]] == ["social.example", "guide.example"]
    assert (jobs, github.ordered, len(github.asked)) == ([], ordered, asked_for)
    whole = (await client.get(f"/sites/{asked}/geo/answers")).json()
    assert next(c for c in whole if c["question"] == "q1" and c["engine"] == "aimode")["status"] == "named"
    file = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert "| Named as Jan Voorbeeld |" in file and "confirmed: Jan Voorbeeld." in file and "named without a link to the site in 1." in file

    # And back again: the owner says that this is somebody else. Then it is no hint either.
    got = (await confirm(client, asked, "Café Lumo")).json()["answers"]
    assert (cell(got, engine="aimode")["status"], cell(got, engine="aimode")["similar"], got["total"]["named"]) == ("absent", False, 0)


async def test_a_name_that_only_an_agent_suggests(client, github, db, jobs, keyed):  # noqa: F811
    await audit(client, jobs, keyed)
    q1, q2, _ = WRITTEN["questions"]
    github.engines = {"chatgpt": [{"answers": [said(q1, text="Go to Cafe.", similar=True, names=["Cafe"]), said(q2)]}]}
    await jobs.pop()
    got = await geo(client, keyed)
    assert got["names"] == {"names": ["Cafe"], "confirmed": False} and got["answers"]["names"] == []
    assert (cell(got["answers"])["status"], cell(got["answers"])["similar"]) == ("absent", True) and got["answers"]["total"]["named"] == 0
    # A change of the questions says nothing about the names.
    got = (await write(client, keyed, (LUNCH, "team lunch town", "q1"), ("Do you cater?", "catering town"))).json()
    assert got["names"] == {"names": ["Cafe"], "confirmed": False} and cell(got["answers"])["status"] == "absent"
    got = (await confirm(client, keyed, "Cafe")).json()
    assert cell(got["answers"])["names"] == ["Cafe"] and [q["text"] for q in got["questions"]] == [LUNCH, "Do you cater?", WHO]
    # No later audit takes that back, and the questions can still be changed.
    got = await audit(client, jobs, keyed)
    assert got["names"]["confirmed"] and (await write(client, keyed)).json()["names"] == {"names": ["Cafe"], "confirmed": True}
    await jobs.pop()
    github.answers[QUESTIONS] = WRITTEN | {"names": ["Somebody Else"]}
    got = await audit(client, jobs, keyed)
    assert got["run"]["steps"][1]["id"] == "questions" and got["names"] == {"names": ["Cafe"], "confirmed": True}
    # The assistants are asked about the owner's names and not about the new suggestion.
    assert (await db.scalar(select(GeoReport.data["names"]).where(GeoReport.kind == measured.ANSWERS).order_by(GeoReport.created_at.desc()).limit(1))) == ["Cafe"]


async def test_names_come_before_the_first_questions(client, github, db, jobs, keyed):  # noqa: F811
    """There is nothing to ask yet. The audit still writes the questions, and the names stay those of the owner."""
    await db.execute(update(Site).values(country="NL", language="en"))
    await db.commit()
    got = (await confirm(client, keyed, "Jan Voorbeeld")).json()
    assert got["names"] == {"names": ["Jan Voorbeeld"], "confirmed": True} and got["questions"] == []
    got = await audit(client, jobs, keyed)
    assert "questions" in [step["id"] for step in got["run"]["steps"]] and len(got["questions"]) == 3
    assert got["names"] == {"names": ["Jan Voorbeeld"], "confirmed": True}


@pytest.mark.parametrize("text, named", [
    ("Café Lumo is the one.", True), ("CAFE LUMO is the one.", True), ("Try **Cafe-Lumo**, it’s good", True), ("Café Lumo’s cakes", True), ("- [Cafe Lumo](https://x.example/a)", True),
    ("Cafe Lumos is another one", False), ("Netcafe Lumo", False), ("Cafelumo", False), ("The best cafe. Lumo is a lamp", False), ("- Cafe\n- Lumo", False),
    ("See https://x.example/cafe-lumo", False), ("See x.example/in-cafe-lumo", False), ("Write to cafe-lumo@mail.example", False), ("On cafe-lumo.example", False),
])  # fmt: skip
async def test_which_text_has_the_name(client, github, jobs, asked, text, named):  # noqa: F811
    q1, *_ = WRITTEN["questions"]
    await confirm(client, asked, "Café Lumo")
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1, text=text)])
    assert (cell(got)["status"], cell(got)["names"]) == (("named", ["Café Lumo"]) if named else ("absent", []))
    assert not cell(got)["unsure"]


async def test_a_title_is_not_the_answer(client, github, jobs, asked):  # noqa: F811
    """Neither that of a source, nor that of one without an address, which the script takes for a hint."""
    q1, q2, _ = WRITTEN["questions"]
    await confirm(client, asked, "Jan Voorbeeld")
    got = await measure(client, github, jobs, asked, chatgpt=[
        said(q1, sources=[link(PROFILE, title="Jan Voorbeeld")]), said(q2, names=[], similar=True, hidden=1),
    ])  # fmt: skip
    assert got["total"] == {"cited": 0, "named": 0, "of": 2} and [cell(got, q)["similar"] for q in ("q1", "q2")] == [False, True]
    assert "or in the title of a source without an address. Check whether it is you." in (await client.get(f"/sites/{asked}/geo/report.md")).text


async def test_a_name_that_the_question_has_already(client, github, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    who = {"id": "q3", "text": "Who is Jan Voorbeeld?"}
    await write(client, asked, (LUNCH, "team lunch town", "q1"), (PRICE, "lunch price town", "q2"), (who["text"], "Jan Voorbeeld", "q3"))
    assert [q["by_name"] for q in (await geo(client, asked))["questions"]] == [False, False, True]
    await confirm(client, asked, "Jan Voorbeeld", "Café Lumo")
    got = await measure(
        client, github, jobs, asked,
        overview=[said(q1), said(who, text="I know nothing about Jan Voorbeeld.", names=["Jan Voorbeeld"])],
        aimode=[said(q1), said(who, text="Jan-Voorbeeld runs Cafe Lumo.", names=["Jan Voorbeeld", "Café Lumo"])],
        chatgpt=[said(q1), said(who, text="Nobody that I know of.", names=[])],
    )  # fmt: skip
    cells = [cell(got, "q3", engine) for engine in ("overview", "aimode", "chatgpt")]
    assert [(c["status"], c["repeats"], c["names"]) for c in cells] == [("absent", "name", []), ("named", None, ["Café Lumo"]), ("absent", None, [])]
    assert got["by_name"] == {"cited": 0, "named": 1, "of": 3} and got["total"] == {"cited": 0, "named": 0, "of": 3}
    file = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert "by its name, counted apart: cited in 0 of 3, named in 1, 1 to check." in file
    assert "|  | By name: Who is Jan Voorbeeld? | Repeats your name | Named as Café Lumo | Not mentioned |" in file
    assert "Repeats your name: the question already has it. Read the answer to see whether it knows you." in file


@pytest.mark.parametrize("question, has_it", [
    ("Who runs cafe.example.dev?", True), ("Is https://www.cafe.example.dev/menu any good?", True), ("What do you know about Cafe.Example.dev", True), ("Is shop.cafe.example.dev safe?", True),
    ("Who is notcafe.example.dev?", False), ("Who is cafe.example?", False), ("Is cafe.example.dev.evil.example safe?", False), ("Who is behind this café?", False),
])  # fmt: skip
async def test_an_address_that_the_question_has_already(client, github, jobs, asked, question, has_it):  # noqa: F811
    """Whoever is asked about an address writes it down again. A link to the site is more than that."""
    q1 = {"id": "q1", "text": question}
    await write(client, asked, (question, "lunch town", "q1"), (PRICE, "lunch price town", "q2"))
    got = await measure(client, github, jobs, asked, overview=[said(q1, "cited")], aimode=[said(q1, "named")], chatgpt=[said(q1)])
    cells = [cell(got, "q1", engine) for engine in ("overview", "aimode", "chatgpt")]
    assert [(c["status"], c["repeats"]) for c in cells] == [("cited", None), ("absent", "address") if has_it else ("named", None), ("absent", None)]
    assert got["total"] == {"cited": 1, "named": 0 if has_it else 1, "of": 3} and not any(c["unsure"] or c["similar"] for c in cells)
    file = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert ("named without a link to the site in 0, 1 to check." in file) == ("| Repeats your address |" in file) == has_it
    assert ("Repeats your address: the question already has it. Read the answer to see whether it knows you." in file) == has_it


async def test_an_answer_with_the_address_of_the_question_and_a_name(client, github, db, jobs, asked):  # noqa: F811
    """The name is what the question did not have. Until it is confirmed it is a hint, here too."""
    who = {"id": "q3", "text": "Who is cafe.example.dev?"}
    await write(client, asked, (LUNCH, "team lunch town", "q1"), (PRICE, "lunch price town", "q2"), (who["text"], "cafe.example.dev", "q3"))
    await suggest(db, "Jan Voorbeeld")
    got = await measure(
        client, github, jobs, asked,
        overview=[said(who, "named", text="cafe.example.dev is a site.")],
        aimode=[said(who, "named", text="Jan Voorbeeld runs cafe.example.dev.")],
        chatgpt=[said(who, "named", text=CUT, cut=True, names=["Jan Voorbeeld"])],
    )  # fmt: skip
    engines = ("overview", "aimode", "chatgpt")
    assert [(c["status"], c["repeats"], c["similar"]) for c in (cell(got, "q3", e) for e in engines)] == [("absent", "address", False), ("absent", "address", True), ("absent", "address", True)]
    assert got["by_name"] == {"cited": 0, "named": 0, "of": 3}
    got = (await confirm(client, asked, "Jan Voorbeeld")).json()["answers"]
    assert [(c["status"], c["repeats"], c["names"], c["below"]) for c in (cell(got, "q3", e) for e in engines)] == [
        ("absent", "address", [], False), ("named", None, ["Jan Voorbeeld"], False), ("named", None, ["Jan Voorbeeld"], True),
    ]  # fmt: skip
    assert got["by_name"] == {"cited": 0, "named": 2, "of": 3}
    # An older script has not said which names are in the rest of a long answer.
    got = await measure(client, github, jobs, asked, chatgpt=[said(who, "named", text=CUT, cut=True)])
    assert (cell(got, "q3")["repeats"], cell(got, "q3")["unsure"]) == ("address", True)
    # Both are in the question: then neither says anything.
    both = {"id": "q3", "text": "Is Jan Voorbeeld of cafe.example.dev any good?"}
    await write(client, asked, (LUNCH, "team lunch town", "q1"), (PRICE, "lunch price town", "q2"), (both["text"], "Jan Voorbeeld", "q3"))
    got = await measure(client, github, jobs, asked, aimode=[said(both, "named", text="Jan Voorbeeld?")], chatgpt=[said(both, text="Jan Voorbeeld?")])
    assert [(cell(got, "q3", e)["status"], cell(got, "q3", e)["repeats"]) for e in ("aimode", "chatgpt")] == [("absent", "address"), ("absent", "name")]


async def test_older_measurements_with_the_address_in_the_question(client, github, db, jobs, asked):  # noqa: F811
    """They were kept as `named`, and so was what they were compared with. None of it is asked or written anew."""
    q1, who = WRITTEN["questions"][0], {"id": "q3", "text": "Who is cafe.example.dev?"}
    await write(client, asked, (LUNCH, "team lunch town", "q1"), (PRICE, "lunch price town", "q2"), (who["text"], "cafe.example.dev", "q3"))
    await measure(client, github, jobs, asked, overview=[said(q1, "named"), said(who, "named")], aimode=[said(q1), said(who, "cited")], chatgpt=[said(q1), said(who)])
    report = await db.scalar(select(GeoReport).where(GeoReport.kind == measured.ANSWERS))
    then = [
        {"country": "NL", "engine": engine, "text": text, "status": "named", "at": "2026-01-01T10:00:00Z"} for engine in ("overview", "aimode", "chatgpt") for text in (q1["text"], who["text"])
    ]  # fmt: skip
    kept = {**report.data, "before": then, "questions": [{k: v for k, v in q.items() if k != "by_name"} for q in report.data["questions"]]}
    await db.execute(update(GeoReport).where(GeoReport.id == report.id).values(data=kept))
    await db.commit()
    got = (await geo(client, asked))["answers"]
    assert [(cell(got, "q3", e)["status"], cell(got, "q3", e)["repeats"], cell(got, "q3", e)["before"]) for e in ("overview", "aimode", "chatgpt")] == [
        ("absent", "address", None), ("cited", None, None), ("absent", None, None),
    ]  # fmt: skip
    assert got["total"] == {"cited": 1, "named": 1, "of": 6} and got["compared"]["before"] == {"cited": 0, "named": 3, "of": 3}
    assert cell(got, "q1", "overview")["before"]["status"] == "named"
    # The next one is compared with what was certain, and not with the answer that only repeats the address.
    got = await measure(client, github, jobs, asked, overview=[said(q1), said(who, "cited")], aimode=[said(q1), said(who, "named")], chatgpt=[said(q1), said(who, "cited")])
    was = [cell(got, "q3", e)["before"] for e in ("overview", "aimode", "chatgpt")]
    assert [one and one["status"] for one in was] == [None, None, "absent"] and cell(got, "q1", "overview")["before"]["status"] == "named"


CUT = "A long answer. " * 20 + "And then"


@pytest.mark.parametrize("answer, status, names, unsure", [
    # The script looks through the whole text, and says so.
    ({"names": ["Jan Voorbeeld"], "similar": True}, "named", ["Jan Voorbeeld"], False),
    ({"names": []}, "absent", [], False),
    # An older script only says that it has seen one of the names, or something like them in the title of a hidden source.
    ({"similar": True}, "named", ["Jan Voorbeeld"], False),
    ({"similar": True, "hidden": 1}, "absent", [], True),
    ({"similar": False}, "absent", [], True),
    ({"similar": True, "cut": False}, "absent", [], False),
])  # fmt: skip
async def test_an_answer_that_was_cut(client, github, jobs, asked, answer, status, names, unsure):  # noqa: F811
    q1, *_ = WRITTEN["questions"]
    await confirm(client, asked, "Jan Voorbeeld")
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1, **{"text": CUT, "cut": True} | answer)])
    now = cell(got)
    assert (now["status"], now["names"], now["unsure"], now["below"]) == (status, names, unsure, status == "named")
    file = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert ("- Not certain: only the first part" in file) == ("| Not mentioned, not certain" in file) == unsure


@pytest.mark.parametrize("names, status, found", [
    (["Jan Voorbeeld", "Café Lumo"], "named", ["Jan Voorbeeld", "Café Lumo"]), (["Café Lumo"], "absent", []), (["Lumo Lunch"], "absent", []),
])  # fmt: skip
async def test_an_older_measurement_that_had_several_names(client, github, db, jobs, asked, names, status, found):  # noqa: F811
    """It counts only if each of the names that it has looked for is the owner's. Pass cannot tell which it was."""
    q1, *_ = WRITTEN["questions"]
    await suggest(db, "Jan Voorbeeld", "Café Lumo")
    await measure(client, github, jobs, asked, chatgpt=[said(q1, text=CUT, cut=True, similar=True)])
    now = cell((await confirm(client, asked, *names)).json()["answers"])
    assert (now["status"], now["names"], now["unsure"]) == (status, found, status == "absent")


async def test_a_name_added_later_may_be_further_down(client, github, jobs, asked):  # noqa: F811
    """The script has looked for one name in the whole text, and nobody for the other. The next measurement looks for both."""
    q1, *_ = WRITTEN["questions"]
    await confirm(client, asked, "Jan Voorbeeld")
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1, text=CUT, cut=True, names=[])])
    assert not cell(got)["unsure"]
    got = (await confirm(client, asked, "Jan Voorbeeld", "Café Lumo")).json()["answers"]
    assert cell(got)["unsure"] and cell(got)["status"] == "absent"
    # The last word may be a part of another one.
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1, text=CUT + " Café Lumo", cut=True, names=[])])
    assert (cell(got)["status"], cell(got)["unsure"]) == ("absent", False)


async def test_then_and_now_go_by_the_same_names(client, github, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    first, again = [said(q1, text=JAN), said(q2, "cited")], [said(q1), said(q2, "cited")]
    await measure(client, github, jobs, asked, chatgpt=first)
    got = await measure(client, github, jobs, asked, chatgpt=again)
    assert cell(got)["before"]["status"] == "absent" and got["compared"]["now"]["of"] == 2
    # What was before went by the address alone.
    got = (await confirm(client, asked, "Jan Voorbeeld")).json()["answers"]
    assert got["compared"] is None and all(c["before"] is None for c in got["answers"])
    # Other letters are no other name, and the next time both go by it.
    await measure(client, github, jobs, asked, chatgpt=first)
    assert (await confirm(client, asked, "JAN  Voorbeeld")).status_code == 200
    got = await measure(client, github, jobs, asked, chatgpt=again)
    assert (cell(got)["status"], cell(got)["before"]["status"]) == ("absent", "named")
    assert got["compared"]["before"] == {"cited": 1, "named": 1, "of": 2} and got["compared"]["now"] == {"cited": 1, "named": 0, "of": 2}
    got = (await confirm(client, asked, "Café Lumo")).json()["answers"]
    assert got["compared"] is None
    # What is not certain is nothing to compare with: then it is the last one that was.
    certain, unsure = got["asked_at"], await measure(client, github, jobs, asked, chatgpt=[said(q1, text=CUT, cut=True), said(q2, "cited")])
    assert cell(unsure)["unsure"] and cell(unsure)["before"] is None and unsure["compared"]["now"]["of"] == 1
    got = await measure(client, github, jobs, asked, chatgpt=[said(q1, text="Go to Café Lumo"), said(q2, "cited")])
    assert (cell(got)["status"], cell(got)["before"]["at"], cell(got, "q2")["before"]["at"]) == ("named", certain, unsure["asked_at"])


async def test_the_names_belong_to_these_customers(client, github, db, jobs, asked):  # noqa: F811
    q1, *_ = WRITTEN["questions"]
    await confirm(client, asked, "Jan Voorbeeld")
    await measure(client, github, jobs, asked, chatgpt=[said(q1, text=JAN)])
    await db.execute(update(Site).values(country="BE"))
    await db.commit()
    got = await geo(client, asked)
    # Others have not been asked about, and the measurement still goes by the names of its own customers.
    assert got["names"] == {"names": [], "confirmed": False} and cell(got["answers"])["status"] == "named"
    got = (await confirm(client, asked, "Lumo Lunch")).json()
    assert got["answers"]["names"] == ["Jan Voorbeeld"] and cell(got["answers"])["status"] == "named"


@pytest.mark.parametrize("names, said_so", [
    (["H&M"], "“H&M” is too short"), (["Café Lumo", "Lu-mo", "K.L.M."], "“K.L.M.” is too short"), (["1234567"], "at least 4 letters"), (["x" * 81], "up to 80"),
    ([f"Name {'x' * n}" for n in range(6)], "At most 5"),
])  # fmt: skip
async def test_names_that_cannot_be_confirmed(client, asked, names, said_so):
    refused = await confirm(client, asked, *names)
    assert refused.status_code == 422 and said_so in refused.json()["detail"]["message"]
    assert (await geo(client, asked))["names"]["confirmed"] is False


async def test_the_list_of_names(client, db, asked):
    got = (await confirm(client, asked, "  Café   Lumo ", "", "cafe-lumo", "Jan Voorbeeld")).json()
    assert got["names"] == {"names": ["Café Lumo", "Jan Voorbeeld"], "confirmed": True} and len(got["questions"]) == 3
    assert (await confirm(client, asked)).json()["names"] == {"names": [], "confirmed": True}
    # What an agent suggests and nobody could confirm is not suggested.
    await suggest(db, "KLM", "Café Lumo")
    assert (await geo(client, asked))["names"] == {"names": ["Café Lumo"], "confirmed": False}
    await db.execute(update(Site).values(country=None))
    await db.commit()
    assert (await geo(client, asked))["names"] is None and (await confirm(client, asked, "Café Lumo")).status_code == 409


# --- Then and now -------------------------------------------------------------------------


async def test_then_and_now(client, github, db, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    github.engines = {
        "overview": [{"answers": [said(q1, "cited"), {"id": "q2", "text_asked": PRICE, "state": "not_shown"}]}, {"answers": [said(q1), said(q2, "cited")]}],
        "aimode": [{"answers": [said(q1, "named"), said(q2)]}, {"state": "failed", "why": "olostep_failed", "answers": []}],
    }  # fmt: skip
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    assert got["compared"] is None and all(c["before"] is None for c in got["answers"])
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    before = {(c["question"], c["engine"]): c["before"] and c["before"]["status"] for c in got["answers"]}
    assert before["q1", "overview"] == "cited" and before["q2", "overview"] == "not_shown" and before["q2", "aimode"] == "absent"
    # Only what is there both times: AI Overview once, ChatGPT twice.
    then = got["compared"]
    assert (then["before"], then["now"], then["changed"]) == ({"cited": 1, "named": 0, "of": 3}, {"cited": 0, "named": 0, "of": 3}, 1)
    assert then["since"][:4] == "20" + str(datetime.now(timezone.utc).year)[2:]

    # AI Mode failed the last time, so it is compared with the time before. A question in other words has no past.
    await write(client, asked, (LUNCH, "lunch team town"), ("What is the price of lunch?", "lunch price town"))
    await look_again(client, asked)
    await jobs.pop()
    got = (await geo(client, asked))["answers"]
    before = {(c["question"], c["engine"]): c["before"] and c["before"]["status"] for c in got["answers"] if c["question"] != "q3"}
    assert before == {
        ("q1", "overview"): "absent", ("q1", "aimode"): "named", ("q1", "chatgpt"): "absent",
        ("q2", "overview"): None, ("q2", "aimode"): None, ("q2", "chatgpt"): None,
    }  # fmt: skip

    # Another country is another story.
    await db.execute(update(Site).values(country="BE"))
    await db.commit()
    await write(client, asked, (LUNCH, "lunch team town"))
    await look_again(client, asked)
    await jobs.pop()
    assert all(c["before"] is None for c in (await geo(client, asked))["answers"]["answers"])


async def test_the_price_that_was_seen_is_the_most_that_is_paid(client, github, jobs, asked):  # noqa: F811
    refused = await look_again(client, asked, credits=18)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "price_changed") and not jobs
    await write(client, asked)
    refused = await look_again(client, asked)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "no_questions")


async def test_download_without_results(client, github, jobs, asked):  # noqa: F811
    github.answers[GOOGLE] = googled(search(1) | {"state": "nothing", "looked": 0, "hidden": 0, "site": None, "above": [], "results": []})
    await audit(client, jobs, asked)
    file = (await client.get(f"/sites/{asked}/geo/report.md")).text
    assert f"| 1 | {LUNCH} | No results |" in file and "first 0" not in file


async def test_download(client, github, jobs, asked):  # noqa: F811
    q1, q2, _ = WRITTEN["questions"]
    github.engines = {"chatgpt": [{"answers": [said(q1, "cited"), said(q2)]}] * 2}
    await audit(client, jobs, asked)
    await jobs.pop()
    await look_again(client, asked)
    await jobs.pop()
    file = (await client.get(f"/sites/{asked}/geo/report.md")).text
    for part in ("| # | Question | Google | Google AI Overview | Google AI Mode | ChatGPT |", f"| 1 | {LUNCH} | Place 4 | Not mentioned | Not mentioned | Cited |",
                 f"| 2 | {PRICE} | Not in the first 9, 1 unknown, approximate |", "Google: the site came up for 1 of 2 questions.", "AI answers: cited in 1 of 6,",
                 "proves nothing", "- Unknown: a result without an address", "- Approximate: "):  # fmt: skip
        assert part in file, part
    # These are only in the JSON.
    assert "An answer to" not in file and "bean.example/lunch" not in file.split("## Questions of customers")[1].split("## Competitors")[0]
    assert "these are not the local results" not in file
    whole = (await client.get(f"/sites/{asked}/geo/report.json")).json()
    assert whole["google"]["searches"][0]["place"]["position"] == 4 and whole["ai_answers"]["answers"][2]["text"] == f"An answer to {LUNCH}"
    assert "can_retry" not in whole["ai_answers"] and "b-chatgpt" not in json.dumps(whole)


# --- Whose it is --------------------------------------------------------------------------


async def test_nobody_else_can_get_at_it(client, github, jobs, asked, two_people):  # noqa: F811
    await switch_user(client, github, "anna", 77)
    for method, path, body in (
        ("PUT", "olostep", {"ready": True}), ("PUT", "questions", {"questions": []}), ("PUT", "names", {"names": []}), ("GET", "answers", None),
        ("POST", "answers", {"credits": 100}), ("POST", "answers/stop", None), ("POST", "answers/retry", {"credits": 100}),
    ):  # fmt: skip
        assert (await client.request(method, f"/sites/{asked}/geo/{path}", json=body, headers=ORIGIN)).status_code == 404
        if method != "GET":
            assert (await client.request(method, f"/sites/{asked}/geo/{path}", json=body, headers={"Origin": "https://evil.example"})).status_code == 403
    assert not jobs


async def test_another_address_ends_it(client, github, jobs, asked):  # noqa: F811
    await look_again(client, asked)
    await connect(client, production_url="https://other.example")
    await jobs.pop()
    assert github.asked == [] and (await geo(client, asked))["answers"] is None


async def test_the_site_is_removed(client, github, jobs, asked):  # noqa: F811
    github.answer_plans = [["", f"{asks('overview')} in_progress", *[""] * 20]]
    tasks = []

    async def remove() -> None:
        assert (await client.delete(f"/sites/{asked}", headers=ORIGIN)).status_code == 204

    github.on_event = lambda event: tasks.append(asyncio.ensure_future(remove())) if "in_progress" in event else None
    await look_again(client, asked)
    await jobs.pop()
    await asyncio.gather(*tasks)
    assert github.cancels and github.cancels[0][0] == 900


async def test_two_servers(client, github, db, jobs, asked):  # noqa: F811
    await look_again(client, asked)
    report_id = await db.scalar(select(GeoReport.id).where(GeoReport.kind == "answers"))
    await asyncio.gather(jobs.pop(), app_jobs.run_geo(report_id))
    assert len(github.asked) == 1 and github.ordered == list(ENGINES)


async def test_migration_back_keeps_the_audits(anyio_backend):
    from sqlalchemy.ext.asyncio import create_async_engine

    name = f"pass_0012_{uuid.uuid4().hex[:8]}"
    await asyncio.to_thread(create_database, name)
    await asyncio.to_thread(alembic, "upgrade", "head", database=name)
    engine = create_async_engine(database_url(name))
    user, site_id = uuid.uuid4(), uuid.uuid4()
    steps = json.dumps({"steps": [{"id": i} for i in ("checks", "questions", "google", "research", "review")]})
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO users (id, github_id, login) VALUES (:u, 1, 'x')"), {"u": user})
        await conn.execute(
            text("INSERT INTO sites (id, user_id, repo, github_repo_id, installation_id, default_branch) VALUES (:s, :u, 'o/r', 1, 1, 'main')"),
            {"s": site_id, "u": user},
        )
        for kind in ("audit", "answers"):
            await conn.execute(
                text("INSERT INTO geo_reports (id, site_id, kind, status, data) VALUES (:r, :s, :k, 'done', cast(:d AS jsonb))"),
                {"r": uuid.uuid4(), "s": site_id, "k": kind, "d": steps},
            )
    await asyncio.to_thread(alembic, "downgrade", "0011", database=name)
    async with engine.begin() as conn:
        ((kind, data),) = (await conn.execute(text("SELECT kind, data FROM geo_reports"))).all()
    assert kind == "audit" and [s["id"] for s in data["steps"]] == ["checks", "research", "review"]
    await asyncio.to_thread(alembic, "upgrade", "head", database=name)
    await engine.dispose()


def test_the_prices_are_those_of_the_script():
    from app.geo import olostep
    from tests.test_olostep import olostep as script

    assert (olostep.GOOGLE_CREDITS, olostep.ANSWER_CREDITS, tuple(olostep.ENGINES)) == (script.GOOGLE_CREDITS, script.ANSWER_CREDITS, tuple(script.ENGINES))
    assert (olostep.audit_price(10), olostep.answers_price(10)) == (100, 90)
    assert [t.total_seconds() / 60 for t in measured.LOOK_AT] == [7, 10, 15, 40]
    assert set(audit_job.JOBS.values()) == {QUESTIONS, GOOGLE, RESEARCH, REVIEW} and research()["version"] == 1 and CUSTOMERS["country"] == "NL"
    assert isinstance(AuditGitHub, type)
