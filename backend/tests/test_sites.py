import uuid

import pytest
from sqlalchemy import func, select, update

from app.config import get_settings
from app.models import AgentRun, Event, Request, RequestStatus, Site
from tests.conftest import connect_with_claude, log_in, repo

pytestmark = pytest.mark.anyio

ORIGIN = {"Origin": "http://localhost:3000"}


async def switch_user(client, github, login: str, id: int) -> None:
    client.cookies.clear()
    github.user = {"id": id, "login": login}
    await log_in(client, github, f"code-{login}-{github.issued}")


@pytest.fixture
def two_people(monkeypatch):
    monkeypatch.setattr(get_settings(), "allowed_github_logins", "octocat,anna")


async def connect(client, repo_id: int = 10, installation_id: int = 1, **extra):
    body = {"installation_id": installation_id, "repo_id": repo_id, **extra}
    return await client.post("/sites", json=body, headers=ORIGIN)


async def ask(client, site_id: str, text: str = "Add a button", **extra):
    body = {"site_id": site_id, "text": text, **extra}
    return await client.post("/requests", json=body, headers=ORIGIN)


async def events(db, request_id: str) -> list[str]:
    rows = select(Event.text).where(Event.request_id == uuid.UUID(request_id)).order_by(Event.ts)
    return list(await db.scalars(rows))


# --- Repositories -------------------------------------------------------------------------


async def test_repos_come_from_every_installation_and_page(client, github):
    github.page_size = 2
    github.installations["octocat"] = {
        1: [repo(n, f"octocat/r{n}") for n in range(10, 15)],
        2: [repo(20, "Agency/site", push=False), repo(21, "agency/old", archived=True)],
        3: [repo(30, "paused/site")],
        4: [repo(40, "sso/site")],
        5: [repo(50, "last/site", homepage="site.example", private=True)],
    }
    github.suspended, github.blocked = {3}, {4}
    await log_in(client, github)
    data = (await client.get("/github/repos")).json()
    assert data["install_url"] == "https://github.com/apps/pass-test/installations/new"
    writable = {r["full_name"]: r["can_write"] for r in data["repos"]}
    assert writable == {
        "agency/old": False,
        "Agency/site": False,
        "last/site": True,
        **{f"octocat/r{n}": True for n in range(10, 15)},
    }
    last = next(r for r in data["repos"] if r["id"] == 50)
    assert last["installation_id"] == 5 and last["private"] and last["homepage"] == "site.example"


async def test_repos_before_pass_is_installed(client, github, monkeypatch):
    await log_in(client, github)
    assert (await client.get("/github/repos")).json()["repos"] == []
    monkeypatch.setattr(get_settings(), "github_app_slug", "")
    assert (await client.get("/github/repos")).json()["install_url"] is None


async def test_github_failures_are_explained(client, github, db):
    await log_in(client, github)
    github.down = True
    assert (await client.get("/github/repos")).status_code == 502
    github.down = False
    github.token_login.clear()  # access revoked on GitHub
    response = await client.get("/github/repos")
    assert (response.status_code, response.json()["detail"]) == (401, "Sign in with GitHub again")


# --- Connecting ---------------------------------------------------------------------------


async def test_connect_takes_the_details_from_github(client, github, db):
    github.page_size = 1
    github.installations["octocat"] = {
        1: [repo(9, "octocat/other"), repo(10, "octocat/site", branch="trunk", homepage="a.example")]
    }
    await log_in(client, github)
    response = await connect(client)
    assert response.status_code == 201
    site = response.json()
    assert site == {
        "id": site["id"],
        "repo": "octocat/site",
        "github_repo_id": 10,
        "installation_id": 1,
        "default_branch": "trunk",
        "production_url": "https://a.example",
    }
    assert (await client.get("/sites")).json() == [site]

    # Again: the same site, with what changed on GitHub and the new address.
    github.installations["octocat"][1][1] |= {"full_name": "octocat/renamed", "homepage": "b.example"}
    again = (await connect(client)).json()
    assert again == site | {"repo": "octocat/renamed"}
    again = (await connect(client, production_url="shop.example")).json()
    assert (again["id"], again["production_url"]) == (site["id"], "https://shop.example")
    assert (await connect(client, production_url="")).json()["production_url"] is None
    assert len((await client.get("/sites")).json()) == 1


async def test_connect_needs_write_access(client, github, db):
    github.installations["octocat"] = {
        1: [repo(10, "agency/site", push=False), repo(11, "octocat/old", archived=True)]
    }
    github.installations["anna"] = {2: [repo(20, "anna/site")]}
    await log_in(client, github)
    assert (await connect(client, 10)).status_code == 403
    assert (await connect(client, 11)).status_code == 403
    assert (await connect(client, 99)).status_code == 404  # not in the installation
    assert (await connect(client, 20, installation_id=2)).status_code == 404  # someone else's
    assert (await connect(client, 0)).status_code == 422
    for url in ("javascript:alert(1)", "ftp://site.example", "not a url"):
        assert (await connect(client, 10, production_url=url)).status_code == 422
    assert (await client.get("/sites")).json() == []


# --- Ownership ----------------------------------------------------------------------------


async def test_other_peoples_sites_and_requests_are_404(client, github, db, jobs, two_people):
    shared = repo(10, "agency/site", branch="trunk")
    github.installations = {"octocat": {1: [shared]}, "anna": {1: [shared]}}
    await log_in(client, github)
    site_id = await connect_with_claude(client, github)
    request_id = (await ask(client, site_id)).json()["id"]
    await db.execute(
        update(Request).values(status=RequestStatus.review, preview_url="https://p", branch="b")
    )
    await db.commit()

    await switch_user(client, github, "anna", 77)
    assert (await client.get("/sites")).json() == []
    for method, path in [
        ("GET", f"/requests?site_id={site_id}"),
        ("GET", f"/requests/{request_id}"),
        ("GET", f"/requests/{request_id}/changes"),
        ("POST", f"/requests/{request_id}/approve"),
        ("POST", f"/requests/{request_id}/stop"),
        ("DELETE", f"/sites/{site_id}"),
    ]:
        response = await client.request(method, path, headers=ORIGIN)
        assert response.status_code == 404, (method, path)
    assert (await ask(client, site_id)).status_code == 404
    revised = await client.post(
        f"/requests/{request_id}/revise", json={"text": "x"}, headers=ORIGIN
    )
    assert revised.status_code == 404
    assert len(jobs) == 1  # nothing was started for the stranger
    assert await db.scalar(select(Request.status).execution_options(populate_existing=True)) == "review"

    # The same repository can be a site of both, each with its own history.
    own = (await connect(client)).json()["id"]
    assert own != site_id
    assert (await client.get(f"/requests?site_id={own}")).json() == []


async def _left(db) -> list[int]:
    """How many sites, requests, events and runs there are."""
    await db.commit()
    return [
        await db.scalar(select(func.count()).select_from(table))
        for table in (Site, Request, Event, AgentRun)
    ]


async def test_removing_a_site_deletes_what_belongs_to_it(client, github, db, jobs):
    github.installations["octocat"] = {
        1: [repo(10, "octocat/a", branch="trunk"), repo(11, "octocat/b", branch="trunk")]
    }
    await log_in(client, github)
    a, b = [await connect_with_claude(client, github, n) for n in (10, 11)]
    kept = (await ask(client, b)).json()["id"]
    request_id = (await ask(client, a)).json()["id"]
    db.add(Request(text="from before sites", status=RequestStatus.failed))
    assert await _left(db) == [2, 3, 2, 2]
    github.calls.clear()

    assert (await client.delete(f"/sites/{a}", headers=ORIGIN)).status_code == 204
    assert (await client.delete(f"/sites/{a}", headers=ORIGIN)).status_code == 404
    assert [s["id"] for s in (await client.get("/sites")).json()] == [b]
    assert (await client.get(f"/requests/{request_id}")).status_code == 404
    assert (await client.get(f"/requests/{kept}")).status_code == 200
    assert await _left(db) == [1, 2, 1, 1]
    await jobs.pop()  # the job of the removed request does nothing
    assert github.calls == []  # GitHub was not touched

    # The repository can be connected again and starts with an empty history.
    again = (await connect(client)).json()["id"]
    assert (await client.get(f"/requests?site_id={again}")).json() == []


async def test_a_site_stays_while_its_draft_goes_live(client, github, db, jobs):
    github.installations["octocat"] = {1: [repo(10, "octocat/site", branch="trunk")]}
    await log_in(client, github)
    site_id = await connect_with_claude(client, github)
    await ask(client, site_id)
    await db.execute(update(Request).values(status=RequestStatus.deploying))
    before = await _left(db)
    response = await client.delete(f"/sites/{site_id}", headers=ORIGIN)
    assert response.status_code == 409 and "going live" in response.json()["detail"]
    assert await _left(db) == before


# --- History ------------------------------------------------------------------------------


async def test_history_is_per_site_and_newest_first(client, github, db, jobs):
    github.installations["octocat"] = {
        1: [repo(10, "octocat/a", branch="trunk"), repo(11, "octocat/b", branch="trunk")]
    }
    await log_in(client, github)
    a, b = [await connect_with_claude(client, github, n) for n in (10, 11)]
    for text in ("one", "two"):
        await ask(client, a, text)
    await ask(client, b, "three")
    history = (await client.get(f"/requests?site_id={a}")).json()
    assert [(r["text"], r["status"]) for r in history] == [("two", "queued"), ("one", "queued")]
    assert history[0]["updated_at"] == history[0]["created_at"]
    assert (await client.get("/requests")).status_code == 422
    assert (await client.get(f"/requests?site_id={uuid.uuid4()}")).status_code == 404
