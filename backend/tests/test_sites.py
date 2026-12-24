import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from app import worker
from app.auth import get_github_token
from app.config import get_settings
from app.models import Event, GitHubToken, Request, RequestStatus, Site
from tests.conftest import log_in, repo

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


async def ask(client, site_id: str, text: str = "Add a button"):
    body = {"site_id": site_id, "text": text}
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
    site_id = (await connect(client)).json()["id"]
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
        ("DELETE", f"/sites/{site_id}"),
    ]:
        response = await client.request(method, path, headers=ORIGIN)
        assert response.status_code == 404, (method, path)
    assert (await ask(client, site_id)).status_code == 404
    assert len(jobs) == 1  # nothing was started for the stranger
    assert await db.scalar(select(Request.status).execution_options(populate_existing=True)) == "review"

    # The same repository can be a site of both, each with its own history.
    own = (await connect(client)).json()["id"]
    assert own != site_id
    assert (await client.get(f"/requests?site_id={own}")).json() == []


async def test_disconnect_forgets_only_the_site(client, github, db, jobs):
    github.installations["octocat"] = {1: [repo(10, "octocat/site")]}
    await log_in(client, github)
    site_id = (await connect(client)).json()["id"]
    request_id = (await ask(client, site_id)).json()["id"]

    assert (await client.delete(f"/sites/{site_id}", headers=ORIGIN)).status_code == 204
    assert (await client.delete(f"/sites/{site_id}", headers=ORIGIN)).status_code == 404
    assert (await client.get("/sites")).json() == []
    assert (await client.get(f"/requests/{request_id}")).status_code == 404
    kept = await db.scalar(select(Request))
    assert (str(kept.id), kept.site_id) == (request_id, None)
    assert github.calls == []  # GitHub was not touched
    await jobs.pop()  # a job of a disconnected site does nothing
    assert github.calls == []


# --- History ------------------------------------------------------------------------------


async def test_history_is_per_site_and_newest_first(client, github, db, jobs):
    github.installations["octocat"] = {1: [repo(10, "octocat/a"), repo(11, "octocat/b")]}
    await log_in(client, github)
    a, b = [(await connect(client, n)).json()["id"] for n in (10, 11)]
    for text in ("one", "two"):
        await ask(client, a, text)
    await ask(client, b, "three")
    history = (await client.get(f"/requests?site_id={a}")).json()
    assert [(r["text"], r["status"]) for r in history] == [("two", "thinking"), ("one", "thinking")]
    assert history[0]["updated_at"] == history[0]["created_at"]
    assert (await client.get("/requests")).status_code == 422
    assert (await client.get(f"/requests?site_id={uuid.uuid4()}")).status_code == 404


async def test_requests_lost_in_a_restart_are_released(client, github, db, jobs):
    github.installations["octocat"] = {1: [repo(10, "octocat/a")]}
    await log_in(client, github)
    site_id = (await connect(client)).json()["id"]
    ids = {}
    long_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    for name, status, event_at in [
        ("lost", "building", long_ago),
        ("lost shipping", "deploying", long_ago),
        ("still running", "working", datetime.now(timezone.utc)),
        ("done", "live", long_ago),
    ]:
        ids[name] = uuid.UUID((await ask(client, site_id, name)).json()["id"])
        await db.execute(
            update(Request)
            .where(Request.id == ids[name])
            .values(status=RequestStatus(status), created_at=long_ago)
        )
        db.add(Event(request_id=ids[name], source="pass", text="x", ts=event_at))
    await db.commit()
    for _ in range(2):
        history = (await client.get(f"/requests?site_id={site_id}")).json()
    assert {r["text"]: r["status"] for r in history} == {
        "lost": "failed",
        "lost shipping": "review",
        "still running": "working",
        "done": "live",
    }
    assert len(await events(db, str(ids["lost"]))) == 2  # said once


# --- Jobs ---------------------------------------------------------------------------------


async def test_job_works_in_its_site_with_its_users_token(
    client, github, db, jobs, two_people, monkeypatch
):
    """Two people, two repositories, default branch `trunk`, a token renewed halfway."""

    async def agent(*, gh, branch, page_tsx, **_):
        assert page_tsx == "old"
        # Meanwhile another request of the same user renews the token, which ends the old one.
        user_id = await db.scalar(select(Site.user_id).where(Site.repo == gh.repo))
        await db.execute(
            update(GitHubToken)
            .where(GitHubToken.user_id == user_id)
            .values(access_token_expires_at=datetime.now(timezone.utc))
        )
        await db.commit()
        await get_github_token(user_id)
        return {"app/page.tsx": "new"}, "Changed the page"

    monkeypatch.setattr(worker, "run_grok_agent", agent)
    github.installations = {
        "octocat": {1: [repo(10, "octocat/site", branch="trunk")]},
        "anna": {2: [repo(20, "anna/shop", branch="trunk")]},
    }
    await log_in(client, github)
    await ask(client, (await connect(client)).json()["id"])
    await switch_user(client, github, "anna", 77)
    request_id = (await ask(client, (await connect(client, 20, 2)).json()["id"])).json()["id"]

    first, second = jobs
    jobs.clear()
    await second
    assert {(login, path.split("/")[2]) for login, _, path in github.calls} == {("anna", "anna")}
    ready = (await client.get(f"/requests/{request_id}")).json()
    assert (ready["status"], ready["preview_url"]) == ("review", "https://shop.example")
    assert (await client.get(f"/requests/{request_id}/changes")).json()[0]["additions"] == 1

    await client.post(f"/requests/{request_id}/approve", headers=ORIGIN)
    await jobs.pop()
    texts = await events(db, request_id)
    assert (await client.get(f"/requests/{request_id}")).json()["status"] == "live", texts
    assert any(t.startswith("Creating branch pass/req-") and t.endswith("from trunk") for t in texts)
    assert "Merged PR #7 into trunk · merge-s" in texts
    assert "Approved" in texts

    github.calls.clear()
    github.refresh_token = "ghr_secret1"  # the fake remembers one refresh token: the first user's
    await first
    assert {(login, path.split("/")[2]) for login, _, path in github.calls} == {
        ("octocat", "octocat")
    }


async def test_job_without_github_access_says_so(client, github, db, jobs):
    github.installations["octocat"] = {1: [repo(10, "octocat/site", branch="trunk")]}
    await log_in(client, github)
    request_id = (await ask(client, (await connect(client)).json()["id"])).json()["id"]
    await db.execute(
        update(GitHubToken).values(
            access_token_expires_at=datetime.now(timezone.utc),
            refresh_token_expires_at=datetime.now(timezone.utc),
        )
    )
    await db.commit()
    await jobs.pop()
    data = (await client.get(f"/requests/{request_id}")).json()
    assert data["status"] == "failed"
    assert "sign in again" in data["events"][-1]["text"]
