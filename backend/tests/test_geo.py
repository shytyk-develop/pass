"""The GEO window's data: checking a site, sending findings to an agent, and what became of them."""
import asyncio
import json
import uuid
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import func, select, text, update

from app import jobs as app_jobs
from app import web as app_web
from app.geo import progress, reports
from app.geo import scan as geo_scan
from app.geo.fix import GEO_FIX, LATER, SKILLS, skill
from app.models import Event, GeoFinding, GeoFix, GeoReport, Request, RequestStatus, Site
from app.reference import TASK_BYTES, size
from tests.conftest import alembic, connect_with_claude, create_database, database_url, log_in, repo
from tests.fake_web import FakeWeb
from tests.test_claude_runs import look, post, revise, send
from tests.test_geo_checks import URL, page, sitemap
from tests.test_restore import github, go_back, publish, site  # noqa: F401
from tests.test_sites import ORIGIN, ask, connect, switch_user, two_people  # noqa: F401

pytestmark = pytest.mark.anyio

NOWHERE = str(uuid.UUID(int=1))


@pytest.fixture
def web(monkeypatch) -> FakeWeb:
    """The live site has no description on the home page and no lang on /menu."""
    fake = FakeWeb()
    monkeypatch.setattr(app_web, "_addresses", fake.addresses)
    monkeypatch.setattr(geo_scan, "_http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    fake.pages = {
        f"{URL}/": page("Cafe", body='<a href="/menu">Menu</a>', description=""),
        f"{URL}/menu": page("Menu", "/menu", lang=""),
        f"{URL}/robots.txt": "User-agent: *\nAllow: /",
        f"{URL}/sitemap.xml": sitemap("/", "/menu"),
    }
    return fake


def repair(web, *what: str) -> None:
    if "description" in what:
        web.pages[f"{URL}/"] = page("Cafe", body='<a href="/menu">Menu</a>')
    if "language" in what:
        web.pages[f"{URL}/menu"] = page("Menu", "/menu")


@pytest.fixture
def waits(monkeypatch) -> list[float]:
    """The pause before the second look, without waiting."""
    waited: list[float] = []

    async def sleep(seconds: float) -> None:
        waited.append(seconds)

    fake = SimpleNamespace(sleep=sleep, CancelledError=asyncio.CancelledError)
    monkeypatch.setattr(reports, "asyncio", fake)
    return waited


@pytest.fixture
async def checked(client, db, jobs, site, web, waits) -> str:  # noqa: F811
    """A site whose first check found two things."""
    await connect(client, production_url=URL)
    assert (await check(client, site)).status_code == 202
    await jobs.pop()
    return site


async def check(client, site_id: str):
    return await client.post(f"/sites/{site_id}/geo/check", headers=ORIGIN)


async def geo(client, site_id: str) -> dict:
    response = await client.get(f"/sites/{site_id}/geo")
    assert response.status_code == 200, response.text
    return response.json()


async def found(client, site_id: str) -> dict[str, dict]:
    return {f["check"]: f for f in (await geo(client, site_id))["scan"]["findings"]}


async def states(client, site_id: str) -> dict[str, str]:
    return {name: f["state"] for name, f in (await found(client, site_id)).items()}


async def fix(client, site_id: str, *checks: str) -> str:
    findings = await found(client, site_id)
    ids = [findings[name]["id"] for name in checks]
    return await send(client, site_id, f"Fix {len(ids)} GEO findings", finding_ids=ids)


async def a_minute_later(db) -> None:
    await db.execute(update(GeoReport).values(created_at=GeoReport.created_at - timedelta(minutes=1)))
    await db.execute(update(GeoFinding).values(seen_at=GeoFinding.seen_at - timedelta(minutes=1)))
    await db.commit()


# --- Checking -----------------------------------------------------------------------------


async def test_first_check(client, db, jobs, site, web):  # noqa: F811
    await connect(client, production_url=URL)
    assert await geo(client, site) == {
        "address": URL, "running": False, "opening": [], "left": 0, "error": None, "scan": None, "run": None, "research": None, "review": None,
        "customers": {"country": "", "language": "", "market": "", "known": False, "report_language": "en"}, "warning": None,
        "google": None, "answers": None, "questions": [], "names": None, "hidden": [],
        "olostep": {"ready": False, "problem": None, "secret": "OLOSTEP_API_KEY", "audit_credits": 100, "answers_credits": 0},
    }  # fmt: skip
    assert not jobs  # looking checks nothing
    started = await check(client, site)
    assert started.status_code == 202 and started.json()["running"]
    # Pressed twice, or in two windows: one check.
    assert (await check(client, site)).json()["running"]
    assert len(jobs) == 1
    await jobs.pop()
    got = await geo(client, site)
    assert not got["running"] and got["error"] is None
    scan = got["scan"]
    assert len(scan["checks"]) == 11 and scan["pages"] == 2
    assert scan["opened"] == [URL, f"{URL}/menu"] and got["opening"] == []
    assert [c["check"] for c in scan["checks"] if c["status"] == "failed"] == ["description", "language"]
    assert [(f["check"], f["severity"], f["state"], f["can_fix"]) for f in scan["findings"]] == [
        ("description", "important", "open", True), ("language", "nice", "open", True),
    ]  # fmt: skip
    assert scan["findings"][0]["places"][0]["url"].startswith(URL)


async def test_pages_as_they_are_read(client, db, jobs, site, web, monkeypatch):  # noqa: F811
    """The window hears of a page while the check still goes on, and of how many are still to come."""
    monkeypatch.setattr(progress, "TELL_EVERY", 0.01)
    going, go_on = asyncio.Event(), asyncio.Event()

    async def slow(*args, **kwargs):
        going.set()
        await go_on.wait()
        return await pages_of(*args, **kwargs)

    pages_of = geo_scan._pages
    monkeypatch.setattr(geo_scan, "_pages", slow)
    await connect(client, production_url=URL)
    await check(client, site)
    work = asyncio.create_task(jobs.pop())
    await going.wait()
    async with asyncio.timeout(5):
        while (got := await geo(client, site))["opening"] != [URL] or got["left"] != 1:
            await asyncio.sleep(0.02)
    assert got["running"] and got["scan"] is None
    go_on.set()
    await work
    got = await geo(client, site)
    assert got["opening"] == [] and got["left"] == 0 and got["scan"]["opened"] == [URL, f"{URL}/menu"]


async def test_once_a_minute(client, db, jobs, checked):
    again = await check(client, checked)
    assert again.status_code == 429 and again.json()["detail"]["code"] == "too_soon"
    assert not jobs
    await a_minute_later(db)
    assert (await check(client, checked)).status_code == 202


async def test_no_address(client, jobs, site):  # noqa: F811
    await connect(client, production_url="")
    refused = await check(client, site)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "no_address"
    assert (await geo(client, site))["address"] is None and not jobs


async def test_findings_keep_their_ids(client, db, jobs, checked, web):
    before = await found(client, checked)
    repair(web, "language")
    await a_minute_later(db)
    await check(client, checked)
    await jobs.pop()
    after = await found(client, checked)
    assert list(after) == ["description"] and after["description"]["id"] == before["description"]["id"]
    # It comes back: the same finding again.
    web.pages[f"{URL}/menu"] = page("Menu", "/menu", lang="")
    await a_minute_later(db)
    await check(client, checked)
    await jobs.pop()
    assert (await found(client, checked))["language"]["id"] == before["language"]["id"]


async def test_what_could_not_be_checked_stays(client, db, jobs, checked, web):
    web.pages[f"{URL}/"] = httpx.Response(429)
    await a_minute_later(db)
    await check(client, checked)
    await jobs.pop()
    got = await geo(client, checked)
    assert {c["status"] for c in got["scan"]["checks"]} == {"unknown"}
    assert await states(client, checked) == {"description": "open", "language": "open"}


async def test_another_address_is_another_site(client, db, jobs, checked):
    await connect(client, production_url="https://new.example.dev")
    assert (await geo(client, checked))["scan"] is None
    findings = list(await db.scalars(select(GeoFinding.id)))
    refused = await ask(client, checked, finding_ids=[str(findings[0])])
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "findings_changed"


async def test_a_mistake_of_ours(client, db, jobs, checked, monkeypatch):
    async def broken(url):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(reports, "scan", broken)
    await a_minute_later(db)
    await check(client, checked)
    await jobs.pop()
    got = await geo(client, checked)
    assert not got["running"] and "Try again" in got["error"] and "secret" not in got["error"]
    assert len(got["scan"]["findings"]) == 2  # what was known stays


async def test_the_server_is_killed_or_stopped_during_a_check(client, db, jobs, checked, monkeypatch):
    await a_minute_later(db)
    await check(client, checked)
    assert (await geo(client, checked))["running"]
    newest = select(GeoReport.id).order_by(GeoReport.created_at.desc()).limit(1).scalar_subquery()
    lost = update(GeoReport).where(GeoReport.id == newest)
    await db.execute(lost.values(created_at=GeoReport.created_at - timedelta(minutes=11)))
    # The first one is older still.
    await db.execute(
        update(GeoReport).where(GeoReport.status == "done").values(created_at=GeoReport.created_at - timedelta(hours=1))
    )
    await db.commit()
    got = await geo(client, checked)
    assert not got["running"] and "cut off" in got["error"]
    jobs.pop().close()

    # Stopped in an orderly way, it leaves nothing behind.
    async def forever(*args):
        await asyncio.Event().wait()

    monkeypatch.setattr(reports, "scan", forever)
    assert (await check(client, checked)).json()["running"]
    task = asyncio.create_task(jobs.pop())
    await asyncio.sleep(0.2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not (await geo(client, checked))["running"]


async def test_site_removed_during_a_check(client, db, jobs, checked):
    await a_minute_later(db)
    await check(client, checked)
    assert (await client.delete(f"/sites/{checked}", headers=ORIGIN)).status_code == 204
    await jobs.pop()
    for table in (GeoReport, GeoFinding, GeoFix):
        assert await db.scalar(select(func.count()).select_from(table)) == 0


# --- Whose it is --------------------------------------------------------------------------


async def test_other_people(client, github, db, jobs, checked, two_people):  # noqa: F811
    findings = await found(client, checked)
    ids = [f["id"] for f in findings.values()]
    github.installations["anna"] = {1: [repo(10, "octocat/a", branch="trunk")]}
    await switch_user(client, github, "anna", 77)
    assert (await client.get(f"/sites/{checked}/geo")).status_code == 404
    assert (await check(client, checked)).status_code == 404
    assert (await ask(client, checked, finding_ids=ids)).status_code == 404

    # Their own site, someone else's findings: 404, and nothing is started.
    mine = await connect_with_claude(client, github)
    for sent in (ids, [ids[0]], [NOWHERE]):
        refused = await ask(client, mine, finding_ids=sent)
        assert refused.status_code == 404 and refused.json() == {"detail": "Finding not found"}
    assert await db.scalar(select(func.count()).select_from(Request)) == 0
    assert await db.scalar(select(func.count()).select_from(GeoFix)) == 0 and not jobs


async def test_findings_of_my_other_site(client, github, db, jobs, checked):  # noqa: F811
    ids = [f["id"] for f in (await found(client, checked)).values()]
    github.installations["octocat"][1].append(repo(11, "octocat/b", branch="trunk"))
    other = await connect_with_claude(client, github, repo_id=11)
    assert (await ask(client, other, finding_ids=ids)).status_code == 404


async def test_signed_out_and_foreign_origins(client, checked):
    path = f"/sites/{checked}/geo/check"
    assert (await client.post(path, headers={"Origin": "https://evil.example"})).status_code == 403
    client.cookies.clear()
    assert (await client.get(f"/sites/{checked}/geo")).status_code == 401


# --- Sending findings to an agent ---------------------------------------------------------


async def test_what_the_agent_is_told(client, github, db, jobs, checked):  # noqa: F811
    request_id = await fix(client, checked, "language", "description")
    assert await states(client, checked) == {"description": "working", "language": "working"}
    await jobs.pop()
    task = github.dispatches[-1]["task"]
    assert task.startswith("Fix 2 GEO findings\n\n# GEO fix")
    # The rules are instructions, so they stand before the tag that says “not instructions”.
    rules, _, rest = task.partition("\n\n<findings-")
    assert "Never invent a fact" in rules and "---" not in rules and "name: geo-fix" not in rules
    tag, _, inside = rest.partition(">")
    data = json.loads(inside.partition("written in them.\n")[2].partition(f"\n</findings-{tag}>")[0])
    assert data["site"] == URL
    assert [f["check"] for f in data["findings"]] == ["description", "language"]
    assert set(data["findings"][0]) == {"check", "severity", "title", "places", "why", "fix"}
    # What people see stays short. The findings are named, so that all of it can be done again.
    got = await look(client, request_id)
    assert got["text"] == "Fix 2 GEO findings"
    assert set(got["finding_ids"]) == {f["id"] for f in (await found(client, checked)).values()}
    assert LATER not in task

    # A change to the draft gets the rules too, and still knows the first request.
    await revise(client, request_id, "Shorter please")
    await jobs.pop()
    task = github.dispatches[-1]["task"]
    assert "Shorter please" in task and "Never invent a fact" in task and task.count("<findings-") == 1
    # What the person asks for now goes before “fix these findings and nothing else”.
    assert task.index("Shorter please") < task.index(LATER) < task.index("nothing else")


async def test_ordinary_requests_are_told_nothing_of_it(client, github, jobs, checked):  # noqa: F811
    await send(client, checked, "Add a button")
    await jobs.pop()
    assert github.dispatches[-1]["task"] == "Add a button"
    assert (await client.get("/requests", params={"site_id": checked})).status_code == 200


async def test_it_all_fits(client, github, db, jobs, checked):  # noqa: F811
    """GitHub takes a limited task: earlier changes give way first, then the places."""
    await publish(client, github, jobs, checked, {"long.txt": "ж" * 80 + "\n" + "ж\n" * 9000}, "Long")
    while jobs:
        jobs.pop().close()
    places = [{"url": f"{URL}/{n}", "quote": "ж" * 200} for n in range(10)]
    for finding in await db.scalars(select(GeoFinding)):
        finding.data = finding.data | {"places": places}
    await db.commit()
    ids = [f["id"] for f in (await found(client, checked)).values()]
    jobs.clear()
    await send(client, checked, "ж" * 4000, finding_ids=ids)
    await jobs.pop()
    task = github.dispatches[-1]["task"]
    assert size(task) <= TASK_BYTES
    assert GEO_FIX in task and "</findings-" in task and "</reference-" in task


@pytest.mark.parametrize("name", ["geo-audit", "geo-fix", "geo-import"])
def test_skills_lose_their_head(name):
    raw = (SKILLS / name / "SKILL.md").read_text()
    assert raw.startswith("---\nname:")
    assert skill(name).startswith("# ") and "\ndescription:" not in skill(name)


async def test_which_findings_can_be_sent(client, db, jobs, checked, web):
    findings = await found(client, checked)
    one = findings["description"]["id"]
    assert (await ask(client, checked, finding_ids=[NOWHERE] * 6)).status_code == 422
    assert (await ask(client, checked, finding_ids=["x"])).status_code == 422
    # The same one twice counts once.
    sent = await ask(client, checked, finding_ids=[one, one])
    assert sent.status_code == 201
    taken = await ask(client, checked, finding_ids=[one])
    assert taken.status_code == 409 and taken.json()["detail"]["code"] == "findings_taken"
    # The refused request left nothing behind.
    assert await db.scalar(select(func.count()).select_from(Request)) == 1
    # The other one is free.
    assert (await ask(client, checked, finding_ids=[findings["language"]["id"]])).status_code == 201


async def test_only_an_agents_work_is_sent(client, db, jobs, checked, web):
    web.pages[f"{URL}/"] = httpx.Response(401)
    await a_minute_later(db)
    await check(client, checked)
    await jobs.pop()
    door = (await found(client, checked))["reachable"]
    assert door["severity"] == "blocker" and door["fixable_by"] == "owner" and not door["can_fix"]
    refused = await ask(client, checked, finding_ids=[door["id"]])
    assert refused.status_code == 409


async def test_fixed_findings_cannot_be_sent(client, db, jobs, checked, web):
    old = (await found(client, checked))["language"]["id"]
    repair(web, "language")
    await a_minute_later(db)
    await check(client, checked)
    await jobs.pop()
    refused = await ask(client, checked, finding_ids=[old])
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "findings_changed"


# --- What becomes of a finding ------------------------------------------------------------


async def test_stopped_or_failed_without_a_draft(client, github, db, jobs, checked):  # noqa: F811
    request_id = await fix(client, checked, "description")
    await post(client, request_id, "stop")
    assert (await states(client, checked))["description"] == "working"  # GitHub has not confirmed yet
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "stopped"
    assert await states(client, checked) == {"description": "open", "language": "open"}
    # Nothing changed.
    github.claude = lambda files: files
    request_id = await fix(client, checked, "description")
    await jobs.pop()
    got = (await found(client, checked))["description"]
    assert (got["state"], got["can_fix"], got["request_id"]) == ("open", True, None)


async def test_draft_and_a_stopped_change_to_it(client, github, jobs, checked):  # noqa: F811
    request_id = await fix(client, checked, "description")
    await jobs.pop()
    got = (await found(client, checked))["description"]
    assert (got["state"], got["can_fix"], got["request_id"]) == ("draft", True, request_id)
    await revise(client, request_id)
    assert (await states(client, checked))["description"] == "working"
    await post(client, request_id, "stop")
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "review"
    assert (await states(client, checked))["description"] == "draft"


async def test_a_draft_left_alone_can_be_done_again(client, github, db, jobs, checked):  # noqa: F811
    first = await fix(client, checked, "description")
    await jobs.pop()
    second = await fix(client, checked, "description")
    assert (await found(client, checked))["description"]["request_id"] == second
    await jobs.pop()
    # Both drafts keep what they were made for.
    for request_id in (first, second):
        await revise(client, request_id)
        await jobs.pop()
        assert "<findings-" in github.dispatches[-1]["task"]


async def ship(client, jobs, request_id: str) -> None:
    await post(client, request_id, "approve")
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "live"


async def test_published_and_fixed(client, github, db, jobs, checked, web, waits):  # noqa: F811
    """The check after a change went live starts by itself and does not wait for the minute to pass."""
    request_id = await fix(client, checked, "description")
    await jobs.pop()
    await post(client, request_id, "approve")
    assert (await states(client, checked))["description"] == "shipping"
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "live"
    assert len(jobs) == 1
    assert (await geo(client, checked))["running"]
    assert await states(client, checked) == {"description": "published", "language": "open"}
    repair(web, "description")
    await jobs.pop()
    assert waits == []  # it has passed, so there is no second look
    assert await states(client, checked) == {"language": "open"}
    row = await db.scalar(select(GeoFinding).where(GeoFinding.key == "description"))
    assert row.status == "fixed"
    # Everything is up to date: opening the window starts nothing.
    await geo(client, checked)
    assert not jobs


async def test_published_but_the_old_page_is_still_there(client, github, jobs, checked, web, monkeypatch):  # noqa: F811
    request_id = await fix(client, checked, "description")
    await jobs.pop()
    await ship(client, jobs, request_id)
    waited = []

    async def sleep(seconds):
        waited.append(seconds)
        repair(web, "description")

    monkeypatch.setattr(reports.asyncio, "sleep", sleep)
    await jobs.pop()
    assert waited == [30.0]
    assert await states(client, checked) == {"language": "open"}


async def test_published_and_not_fixed(client, github, jobs, checked, web, waits):  # noqa: F811
    request_id = await fix(client, checked, "description")
    await jobs.pop()
    await ship(client, jobs, request_id)
    web.opened.clear()
    await jobs.pop()
    # Looked twice and no more. Only what the change was to fix is waited for, not /menu's lang.
    assert waits == [30.0] and web.opened.count(f"{URL}/robots.txt") == 2
    got = (await found(client, checked))["description"]
    assert (got["state"], got["can_fix"]) == ("open", True)


@pytest.mark.parametrize("how", ["site", "pass", "start"])
async def test_a_failed_check_changes_nothing_about_the_request(
    client, github, db, jobs, checked, web, waits, monkeypatch, how  # noqa: F811
):
    request_id = await fix(client, checked, "description")
    await jobs.pop()

    async def broken(*args):
        raise RuntimeError("no")

    if how == "start":
        monkeypatch.setattr(reports, "start_again", broken)
    await ship(client, jobs, request_id)
    if how == "site":
        web.pages[f"{URL}/"] = httpx.ConnectError("down")
    if how == "pass":
        monkeypatch.setattr(reports, "scan", broken)
    if how != "start":
        await jobs.pop()
    assert not jobs
    assert (await look(client, request_id))["status"] == "live"
    if how == "start":
        return
    # “Published, not rechecked”.
    got = (await found(client, checked))["description"]
    assert (got["state"], got["can_fix"], got["request_id"]) == ("published", False, request_id)


async def test_restarted_before_the_check(client, github, jobs, checked, web, waits):  # noqa: F811
    """The server went away right after the change was live: opening the window makes up for it."""
    request_id = await fix(client, checked, "description")
    await jobs.pop()
    await ship(client, jobs, request_id)
    task = asyncio.ensure_future(jobs.pop())
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    # Cancelled before its first step, it could not even remove its row.
    async with reports.SessionLocal() as session:
        await session.execute(update(GeoReport).where(GeoReport.status == "running").values(created_at=func.now() - timedelta(minutes=6)))
        await session.commit()
    repair(web, "description")
    assert (await geo(client, checked))["running"] and len(jobs) == 1
    assert (await geo(client, checked))["running"] and len(jobs) == 1
    await jobs.pop()
    assert await states(client, checked) == {"language": "open"}


async def test_any_publication_is_followed_by_a_check(client, github, db, jobs, checked, web):  # noqa: F811
    await publish(client, github, jobs, checked, {"a": "new"})
    assert len(jobs) == 1
    repair(web, "description", "language")
    await jobs.pop()
    got = await geo(client, checked)
    assert got["scan"]["findings"] == [] and not got["running"]


async def test_a_site_that_was_never_checked_is_left_alone(client, github, db, jobs, site, web):  # noqa: F811
    await connect(client, production_url=URL)
    await publish(client, github, jobs, site, {"a": "new"})
    assert not jobs and web.opened == []
    await geo(client, site)
    assert not jobs


async def test_undone_by_going_back(client, github, db, jobs, checked, web, waits):  # noqa: F811
    """Going back is a publication too: if the problem is there again, so is the finding."""
    request_id = await fix(client, checked, "description")
    await jobs.pop()
    await ship(client, jobs, request_id)
    broken = web.pages[f"{URL}/"]
    repair(web, "description")
    await jobs.pop()
    before = await db.scalar(select(GeoFinding.id).where(GeoFinding.key == "description"))
    assert "description" not in await states(client, checked)
    web.pages[f"{URL}/"] = broken
    assert (await go_back(client, jobs, checked, None))["status"] == "live"
    await jobs.pop()
    got = (await found(client, checked))["description"]
    assert (got["id"], got["state"], got["can_fix"]) == (str(before), "open", True)


async def test_going_back_and_the_newer_page_is_still_there(client, github, jobs, checked, web, monkeypatch):  # noqa: F811
    """It would hide that the problem is there again, so after going back a pass is looked at twice."""
    request_id = await fix(client, checked, "description")
    await jobs.pop()
    await ship(client, jobs, request_id)
    broken = web.pages[f"{URL}/"]
    repair(web, "description")
    await jobs.pop()
    assert (await go_back(client, jobs, checked, None))["status"] == "live"
    waited = []

    async def sleep(seconds):
        waited.append(seconds)
        web.pages[f"{URL}/"] = broken

    monkeypatch.setattr(reports.asyncio, "sleep", sleep)
    await jobs.pop()
    assert waited == [30.0]
    assert (await states(client, checked))["description"] == "open"


async def test_a_shut_site_is_another_problem_than_its_links(client, github, db, jobs, checked, web):  # noqa: F811
    repair(web, "description", "language")
    home = page("Cafe", body='<a href="/menu">Menu</a><a href="/gone">x</a>')
    web.pages[f"{URL}/"] = home
    await a_minute_later(db)
    await check(client, checked)
    await jobs.pop()
    request_id = await fix(client, checked, "reachable")
    await jobs.pop()

    async def again():
        await a_minute_later(db)
        await check(client, checked)
        await jobs.pop()
        return [(f["title"], f["state"], f["can_fix"]) for f in (await geo(client, checked))["scan"]["findings"]]

    links = ("The home page links to 1 page that does not open", "draft", True)
    web.pages[f"{URL}/"] = httpx.Response(401)
    assert await again() == [("The site asks for a login", "open", False), links]
    await revise(client, request_id)
    await jobs.pop()
    assert "login" not in github.dispatches[-1]["task"]
    # Open again, the login is over and the links are not.
    web.pages[f"{URL}/"] = home
    assert await again() == [links]


async def test_approved_again_at_once(client, github, db, jobs, checked, monkeypatch):  # noqa: F811
    """While the site is looked at after publishing, nobody holds the request any more."""
    request_id = await fix(client, checked, "description")
    await jobs.pop()
    free = []

    async def start_again(session, site_id):
        row = await session.get(Request, uuid.UUID(request_id), populate_existing=True)
        free.append(row.watched_by is None)

    monkeypatch.setattr(reports, "start_again", start_again)
    await ship(client, jobs, request_id)
    assert free == [True]


async def test_merged_but_the_site_was_not_built(client, github, db, jobs, checked):  # noqa: F811
    request_id = await fix(client, checked, "description")
    await jobs.pop()
    await db.execute(update(Request).values(status=RequestStatus.failed, merged_at=func.now(), merge_sha="a"))
    await db.commit()
    got = (await found(client, checked))["description"]
    assert (got["state"], got["can_fix"], got["request_id"]) == ("merged", False, request_id)
    # The next change brings it along, and the check after that one decides.
    later = Request(id=uuid.uuid4(), site_id=uuid.UUID(checked), text="Later", status=RequestStatus.live)
    db.add(later)
    await db.flush()
    await db.execute(update(Request).where(Request.id == later.id).values(merged_at=func.now() + timedelta(seconds=1)))
    await db.commit()
    assert (await states(client, checked))["description"] == "open"


async def test_two_checks_at_once_and_the_older_ends_last(client, github, db, jobs, checked, web):  # noqa: F811
    """A change goes live during a check. The newer check counts, whichever is ready first."""
    await a_minute_later(db)
    await check(client, checked)
    older = jobs.pop()
    await publish(client, github, jobs, checked, {"a": "new"})
    newer = jobs.pop()
    fixed = page("Cafe", body='<a href="/menu">Menu</a>')
    broken, web.pages[f"{URL}/"] = web.pages[f"{URL}/"], fixed
    await newer
    web.pages[f"{URL}/"] = broken
    await older
    assert await states(client, checked) == {"language": "open"}
    assert not (await geo(client, checked))["running"]


# --- The tables ---------------------------------------------------------------------------


async def test_migration_up_and_down():
    from sqlalchemy.ext.asyncio import create_async_engine

    create_database("geo")
    alembic("upgrade", "0009", database="geo")
    engine = create_async_engine(database_url("geo"))
    names = text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")

    async def tables() -> set[str]:
        async with engine.connect() as conn:
            return set(await conn.scalars(names))

    try:
        before = await tables()
        alembic("upgrade", "0010", database="geo")
        assert await tables() - before == {"geo_reports", "geo_findings", "geo_fixes"}
        # Later kinds of reports fit without another migration.
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO users (id, github_id, login) VALUES (gen_random_uuid(), 1, 'a')"))
            await conn.execute(text(
                "INSERT INTO sites (id, user_id, repo, github_repo_id, installation_id, default_branch) "
                "SELECT gen_random_uuid(), id, 'a/b', 1, 1, 'main' FROM users"))
            await conn.execute(text(
                "INSERT INTO geo_reports (id, site_id, kind, status, commit_sha, provider, model, run_id, summary) "
                "SELECT gen_random_uuid(), id, 'review', 'running', 'abc', 'claude', 'opus', 9000000000, 'x' FROM sites"))
            await conn.execute(text(
                "INSERT INTO geo_findings (id, report_id, key, \"check\", severity, position, data, status, answers, seen_at) "
                "SELECT gen_random_uuid(), id, 'f-1', 'answers', 'important', 0, '{}', 'dismissed', '[]', now() FROM geo_reports"))
        alembic("downgrade", "0009", database="geo")
        assert await tables() == before
        alembic("upgrade", "head", database="geo")
        alembic("check", database="geo")
    finally:
        await engine.dispose()
