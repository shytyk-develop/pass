"""Going back to a version, drafts that no longer fit the site, and what Claude knows of the past."""
import asyncio
import uuid

import httpx
import pytest
from sqlalchemy import func, select, update

from app import jobs as app_jobs
from app.agent_setup import OAUTH_SECRET, WORKFLOWS
from app.models import Request, RequestStatus
from app.reference import LIMIT, TASK_BYTES, _reference, _size
from tests.conftest import connect_with_claude, log_in, repo
from tests.git_github import WORKFLOW, GitGitHub
from tests.test_agent_setup import OLD
from tests.test_claude_runs import look, post, revise, send
from tests.test_sites import ORIGIN, ask, events, switch_user, two_people  # noqa: F401

pytestmark = pytest.mark.anyio

LINK = "120000"
RUNS = "100755"


@pytest.fixture
def github(monkeypatch, tmp_path) -> GitGitHub:
    fake = GitGitHub(tmp_path)
    for module in ("app.auth", "app.github"):
        monkeypatch.setattr(
            f"{module}._http",
            lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake), follow_redirects=True),
        )
    fake.push("First commit", {"index.html": "<h1>Café</h1>", "old/menu.txt": "soup", "a": "same"})
    return fake


@pytest.fixture
async def site(client, github, db, jobs, pauses) -> str:
    github.installations["octocat"] = {1: [repo(10, "octocat/a", branch="trunk")]}
    github.push("Add Claude", {WORKFLOW: WORKFLOWS[OAUTH_SECRET]})
    await log_in(client, github)
    site_id = await connect_with_claude(client, github)
    body = {"installation_id": 1, "repo_id": 10, "production_url": "https://cafe.example"}
    await client.post("/sites", json=body, headers=ORIGIN)
    return site_id


async def publish(client, github, jobs, site_id: str, change: dict, text: str = "A change") -> str:
    """Claude makes `change` (None removes a file) and it goes live."""
    github.claude = lambda files: {k: v for k, v in (files | change).items() if v is not None}
    request_id = await send(client, site_id, text)
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "review"
    await post(client, request_id, "approve")
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "live", data["events"][-1]
    github.claude = github.anything
    return request_id


async def plan(client, site_id: str, to: str | None):
    params = {"to": to} if to else {}
    return await client.get(f"/sites/{site_id}/restore", params=params)


async def begin(client, site_id: str, to: str | None, head: str):
    body = {"to": to, "head": head}
    return await client.post(f"/sites/{site_id}/restore", json=body, headers=ORIGIN)


async def go_back(client, jobs, site_id: str, to: str | None) -> dict:
    asked = await plan(client, site_id, to)
    assert asked.status_code == 200, asked.text
    started = await begin(client, site_id, to, asked.json()["head"])
    assert started.status_code == 202, started.text
    assert started.json()["status"] == "deploying" and started.json()["restore"]
    await jobs.pop()
    return await look(client, started.json()["id"])


async def versions(client, site_id: str) -> list[tuple[int, str]]:
    rows = (await client.get(f"/requests?site_id={site_id}")).json()
    return sorted((r["version"], r["text"]) for r in rows if r["version"])


def site_files(github, ref: str = "trunk") -> dict:
    """Everything but the workflows, with modes."""
    return {k: v for k, v in github.tree(ref).items() if not k.startswith(".github/workflows/")}


@pytest.fixture
async def three(client, github, jobs, site) -> list[str]:
    """v1 edits and adds, v2 deletes and adds, v3 edits."""
    return [
        await publish(client, github, jobs, site, {"index.html": "<h1>One</h1>", "new/a.txt": "1"}, "One"),
        await publish(client, github, jobs, site, {"old/menu.txt": None, "b.txt": "2"}, "Two"),
        await publish(client, github, jobs, site, {"index.html": "<h1>Three</h1>"}, "Three"),
    ]


# --- The exact files ----------------------------------------------------------------------


async def test_back_to_the_first_version(client, github, db, jobs, site, three):
    history = github.git("log", "--format=%H", "trunk").split()
    first = await db.scalar(select(Request.merge_sha).where(Request.id == uuid.UUID(three[0])))
    wanted = site_files(github, first)
    assert "old/menu.txt" in wanted and "b.txt" not in wanted

    asked = (await plan(client, site, three[0])).json()
    assert asked["name"] == "v1" and asked["undoes"] == [2, 3]
    assert (asked["commits"], asked["more_commits"], asked["complete"]) == ([], 0, True)

    runs = len(github.dispatches)
    done = await go_back(client, jobs, site, three[0])
    assert done["status"] == "live" and done["text"] == "Back to v1"
    assert site_files(github) == wanted
    assert await versions(client, site) == [(1, "One"), (2, "Two"), (3, "Three"), (4, "Back to v1")]
    assert len(github.dispatches) == runs  # without Claude
    # One commit on top, and everything before it is still there.
    assert github.git("log", "--format=%H", "trunk").split()[1:] == history
    assert github.git("log", "-1", "--format=%s", "trunk") == "Back to v1 (#4)"
    assert (await events(db, done["id"]))[0] == "Going back to v1"


async def test_before_pass(client, github, jobs, site, three):
    start = site_files(github, "trunk~3")
    asked = (await plan(client, site, None)).json()
    assert asked["name"] == "before Pass" and asked["undoes"] == [1, 2, 3]
    done = await go_back(client, jobs, site, None)
    assert (done["status"], done["text"]) == ("live", "Back to before Pass")
    assert site_files(github) == start


async def test_undo_the_undo(client, github, jobs, site, three):
    third = site_files(github)
    await go_back(client, jobs, site, three[0])
    asked = (await plan(client, site, three[2])).json()
    assert asked["undoes"] == [4]
    await go_back(client, jobs, site, three[2])
    assert site_files(github) == third
    assert (await versions(client, site))[-1] == (5, "Back to v3")

    # A restore is a version like any other.
    fourth = next(r for r in (await client.get(f"/requests?site_id={site}")).json() if r["version"] == 4)
    await go_back(client, jobs, site, fourth["id"])
    assert (await versions(client, site))[-1] == (6, "Back to v4")
    assert site_files(github)["index.html"] == site_files(github, "trunk~5")["index.html"]


async def test_every_kind_of_file(client, github, jobs, site):
    """Pictures, links, scripts and odd names come back as they were."""
    base = github.git("rev-parse", "trunk")
    odd = {
        "photo.png": bytes(range(256)),
        "link": "index.html",
        "build.sh": "#!/bin/sh",
        "docs/меню и цены.txt": "Kaffee",
        ".github/CODEOWNERS": "* @old",
        WORKFLOW: WORKFLOWS[OAUTH_SECRET],
    }
    sha = github.commit(github.write(odd, {"link": LINK, "build.sh": RUNS}), "Odd files", base)
    github.git("update-ref", "refs/heads/trunk", sha)
    before = site_files(github)
    assert before["link"][0] == LINK and before["build.sh"][0] == RUNS

    change = {"photo.png": None, "link": None, "build.sh": "echo", ".github/CODEOWNERS": None}
    await publish(client, github, jobs, site, change)
    assert "photo.png" not in site_files(github)
    await go_back(client, jobs, site, None)
    assert site_files(github) == before


async def test_workflows_stay_as_they_are(client, github, jobs, site):
    """An older version would bring back an older file that runs Claude."""
    first = await publish(client, github, jobs, site, {"index.html": "1"})
    github.push("Deploy with Actions", {".github/workflows/deploy.yml": "on: push", ".github/x": "1"})
    await publish(client, github, jobs, site, {"index.html": "2"})
    await go_back(client, jobs, site, first)
    files = github.read()
    assert files[".github/workflows/deploy.yml"] == "on: push" and WORKFLOW in files
    assert ".github/x" not in files and files["index.html"] == "1"


async def test_version_from_before_there_were_workflows(client, github, jobs, site):
    await publish(client, github, jobs, site, {"index.html": "1"})
    old = github.git("rev-parse", "trunk~2")  # no .github there at all
    assert not any(p.startswith(".github") for p in github.tree(old))
    from app.auth import get_github_token  # noqa: F401
    from app.github import GitHubClient
    from app.restore import make_commit

    async def token() -> str:
        return next(iter(github.token_login))

    gh = GitHubClient(token, "octocat/a")
    head = github.git("rev-parse", "trunk")
    sha = await make_commit(gh, "x", old, head)
    assert site_files(github, sha) == site_files(github, old)
    assert WORKFLOW in github.tree(sha)
    # And the other way round: now there are none, so none come back.
    gone = github.push("No workflows", {WORKFLOW: None})
    sha = await make_commit(gh, "x", head, gone)
    assert github.tree(sha) == site_files(github, head)


# --- What it undoes -----------------------------------------------------------------------


async def test_other_commits_are_listed(client, github, jobs, site, three):
    github.push("Fix a typo\n\nDetails", {"index.html": "<h1>Typo</h1>"})
    side = github.commit(github.write(github.read() | {"s": "1"}), "On a side branch", github.git("rev-parse", "trunk"))
    merge = github.commit(github.git("rev-parse", side + "^{tree}"), "Merge side", github.git("rev-parse", "trunk"), side)
    github.git("update-ref", "refs/heads/trunk", merge)

    asked = (await plan(client, site, three[1])).json()
    assert asked["undoes"] == [3]
    assert [c["title"] for c in asked["commits"]] == ["Merge side", "Fix a typo"]
    assert asked["commits"][1]["author"] == "Octo Cat"
    assert asked["commits"][1]["url"].startswith("https://github.com/octocat/a/commit/")

    # Once undone, they are not listed again.
    await go_back(client, jobs, site, three[1])
    assert (await plan(client, site, three[2])).json()["commits"] == []
    assert (await plan(client, site, three[0])).json()["commits"] == []


async def test_long_lists_are_cut(client, github, jobs, site, three):
    for n in range(23):
        github.push(f"Commit {n}", {"n": str(n)})
    asked = (await plan(client, site, three[0])).json()
    assert len(asked["commits"]) == 20 and asked["more_commits"] == 3
    assert asked["commits"][0]["title"] == "Commit 22"


async def test_update_of_the_workflow_is_not_listed(client, github, jobs, site, three):
    github.push("Old file", {WORKFLOW: OLD[-1]})
    await publish(client, github, jobs, site, {"index.html": "4"}, "Four")  # Pass updates it first
    titles = [c["title"] for c in (await plan(client, site, three[0])).json()["commits"]]
    assert titles == ["Old file"]


async def test_rewritten_history(client, github, jobs, site, three):
    alone = github.commit(github.write({"index.html": "all new"}), "Start over")
    github.git("update-ref", "refs/heads/trunk", alone)
    asked = (await plan(client, site, three[0])).json()
    assert asked["complete"] is False and asked["commits"] == []
    await go_back(client, jobs, site, three[0])
    assert site_files(github)["index.html"] == site_files(github, github.pulls[1]["merge_commit_sha"])["index.html"]


async def test_nothing_to_go_back_to(client, github, jobs, site, three):
    assert (await plan(client, site, three[2])).json()["detail"]["code"] == "same"  # live now
    await go_back(client, jobs, site, three[0])
    refused = await plan(client, site, three[0])
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "same"
    head = github.git("rev-parse", "trunk")
    assert (await begin(client, site, three[0], head)).status_code == 409
    assert (await plan(client, site, str(uuid.uuid4()))).status_code == 404


async def test_without_versions_there_is_nothing(client, site):
    assert (await plan(client, site, None)).status_code == 404


async def test_old_versions_ask_their_pull_request(client, github, db, jobs, site, three):
    await db.execute(update(Request).values(merge_sha=None))
    await db.commit()
    first = github.pulls[1]["merge_commit_sha"]
    await go_back(client, jobs, site, three[0])
    assert site_files(github) == site_files(github, first)
    db.expire_all()
    known = await db.scalars(select(Request.merge_sha).order_by(Request.merged_at))
    assert list(known)[:3] == [github.pulls[n]["merge_commit_sha"] for n in (1, 2, 3)]


async def test_version_whose_commit_is_unknown(client, github, db, jobs, site, three):
    await db.execute(
        update(Request).where(Request.id == uuid.UUID(three[0])).values(merge_sha=None, pr_number=99)
    )
    await db.commit()
    refused = await plan(client, site, three[0])
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "lost"


# --- One thing at a time ------------------------------------------------------------------


async def test_double_click_makes_one_restore(client, github, db, jobs, site, three):
    head = github.git("rev-parse", "trunk")
    answers = await asyncio.gather(*(begin(client, site, three[0], head) for _ in range(4)))
    assert {a.status_code for a in answers} == {202} and len({a.json()["id"] for a in answers}) == 1
    assert len(jobs) == 1
    other = await begin(client, site, three[1], head)
    assert other.status_code == 409 and other.json()["detail"]["code"] == "busy"
    await jobs.pop()
    late = await begin(client, site, three[0], head)
    assert late.status_code == 409  # it is done, and the site has moved on
    assert await db.scalar(select(func.count()).where(Request.restore_sha.is_not(None))) == 1


async def test_not_while_something_is_going_on(client, github, jobs, site, three):
    head = github.git("rev-parse", "trunk")
    waiting = await send(client, site)
    for answer in (await plan(client, site, three[0]), await begin(client, site, three[0], head)):
        assert answer.status_code == 409 and answer.json()["detail"]["code"] == "busy"
    await jobs.pop()
    assert (await plan(client, site, three[0])).status_code == 200  # a draft in review may wait
    await post(client, waiting, "approve")
    assert (await begin(client, site, three[0], head)).json()["detail"]["code"] == "busy"


async def test_other_work_waits_for_a_restore(client, github, jobs, site, three):
    waiting = await send(client, site)
    await jobs.pop()
    await begin(client, site, three[0], github.git("rev-parse", "trunk"))
    for answer in (await ask(client, site), await revise(client, waiting), await post(client, waiting, "approve")):
        assert answer.status_code == 409
        assert answer.json()["detail"]["code"] == "restoring"
        assert "going back to v1" in answer.json()["detail"]["message"]
    await jobs.pop()
    assert (await ask(client, site)).status_code == 201


async def test_site_changed_after_the_question(client, github, db, jobs, site, three):
    head = (await plan(client, site, three[0])).json()["head"]
    github.push("Meanwhile", {"index.html": "new"})
    refused = await begin(client, site, three[0], head)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "moved"
    assert [c["title"] for c in (await plan(client, site, three[0])).json()["commits"]] == ["Meanwhile"]


@pytest.mark.parametrize("late", [False, True])
async def test_site_changed_after_the_confirmation(client, github, jobs, site, three, late, monkeypatch):
    head = (await plan(client, site, three[0])).json()["head"]
    started = (await begin(client, site, three[0], head)).json()
    if late:  # when the pull request is open already
        real = github._git_api

        def api(method, rest, path, query, body):
            answer = real(method, rest, path, query, body)
            if (method, path) == ("POST", "pulls"):
                github.push("Meanwhile", {"elsewhere.txt": "new"})
            return answer

        monkeypatch.setattr(github, "_git_api", api)
    else:
        github.push("Meanwhile", {"elsewhere.txt": "new"})
    await jobs.pop()
    data = await look(client, started["id"])
    assert data["status"] == "failed" and not data["merged"]
    assert data["events"][-1]["text"].startswith("The site has changed since you confirmed")
    assert github.git("log", "-1", "--format=%s", "trunk") == "Meanwhile"
    assert all(p["state"] == "closed" for p in github.pulls.values())
    assert len(await versions(client, site)) == 3


async def test_files_that_do_not_match_are_an_error(client, github, db, jobs, site, three):
    """Somebody pushes in the very moment in which GitHub merges."""
    github.before_merge = lambda: github.push("Sneaked in", {"sneaky.txt": "1", "other.txt": "2"})
    head = (await plan(client, site, three[0])).json()["head"]
    started = (await begin(client, site, three[0], head)).json()
    await jobs.pop()
    data = await look(client, started["id"])
    assert data["status"] == "failed" and data["merged"]
    last = data["events"][-1]
    assert last["level"] == "error" and last["text"].endswith("Different files: other.txt, sneaky.txt")
    assert "not exactly v1" in last["text"]
    assert not any("live" in e["text"] for e in data["events"])
    assert len(await versions(client, site)) == 3
    row = next(r for r in (await client.get(f"/requests?site_id={site}")).json() if r["id"] == data["id"])
    assert row["not_built"] and row["version"] is None

    asked = (await plan(client, site, three[0])).json()
    assert [c["title"] for c in asked["commits"]] == ["Sneaked in"] and asked["not_built"] == ["Back to v1"]
    assert (await go_back(client, jobs, site, three[0]))["status"] == "live"
    assert "sneaky.txt" not in github.tree()


# --- Publishing that broke the site -------------------------------------------------------


async def test_back_to_the_current_version_after_a_failed_build(client, github, jobs, site, three):
    good = site_files(github)
    github.claude = lambda files: files | {"index.html": "broken"}
    broken = await send(client, site, "Break it")
    await jobs.pop()
    github.fail_production = True
    await post(client, broken, "approve")
    await jobs.pop()
    assert (await look(client, broken))["status"] == "failed"
    rows = {r["id"]: r for r in (await client.get(f"/requests?site_id={site}")).json()}
    assert rows[broken]["not_built"] and rows[broken]["version"] is None

    asked = (await plan(client, site, three[2])).json()
    assert (asked["name"], asked["undoes"], asked["not_built"]) == ("v3", [], ["Break it"])
    github.fail_production = False
    await go_back(client, jobs, site, three[2])
    assert site_files(github) == good
    rows = {r["id"]: r for r in (await client.get(f"/requests?site_id={site}")).json()}
    assert not rows[broken]["not_built"]


async def test_failed_build_of_a_restore_can_be_checked_again(client, github, jobs, site, three):
    github.fail_production = True
    failed = await go_back(client, jobs, site, three[0])
    assert failed["status"] == "failed" and failed["merged"]
    github.fail_production = False
    assert (await post(client, failed["id"], "approve")).json()["status"] == "deploying"
    await jobs.pop()
    assert (await look(client, failed["id"]))["status"] == "live"
    assert len(github.pulls) == 4 and (await versions(client, site))[-1] == (4, "Back to v1")


# --- Restarts -----------------------------------------------------------------------------

MOMENTS = {
    "nothing done": ("GET", "git/ref/heads/trunk"),
    "commit made": ("POST", "git/refs"),
    "branch made": ("GET", "pulls"),
    "pull request opened": ("POST", "pulls"),
    "merged": ("PUT", "pulls/4/merge"),
    "waiting for the site": ("GET", "deployments"),
}


@pytest.mark.parametrize("moment", MOMENTS)
async def test_restart(client, github, db, jobs, site, three, monkeypatch, moment):
    """The server is killed right after GitHub did something, and before it heard of that."""
    first = github.pulls[1]["merge_commit_sha"]
    started = (await begin(client, site, three[0], github.git("rev-parse", "trunk"))).json()
    real = github._git_api

    def api(method, rest, path, query, body):
        answer = real(method, rest, path, query, body)
        if (method, path) == MOMENTS[moment]:
            raise asyncio.CancelledError
        return answer

    monkeypatch.setattr(github, "_git_api", api)
    with pytest.raises(asyncio.CancelledError):
        await jobs.pop()
    assert (await look(client, started["id"]))["status"] == "deploying"

    monkeypatch.setattr(github, "_git_api", real)
    await app_jobs.pick_up()
    await jobs.pop()
    data = await look(client, started["id"])
    assert data["status"] == "live", data["events"]
    assert site_files(github) == site_files(github, first)
    assert github.git("log", "--format=%s", "trunk").split("\n").count("Back to v1 (#4)") == 1
    assert len(github.pulls) == 4
    texts = [e["text"] for e in data["events"] if not e["text"].startswith("Waiting")]
    assert len(texts) == len(set(texts))


async def test_lost_answer_to_the_merge(client, github, jobs, site, three):
    github.merge_answer_lost = True
    assert (await go_back(client, jobs, site, three[0]))["status"] == "live"
    assert len(github.pulls) == 4


async def test_other_peoples_sites_are_404(client, github, jobs, site, three, two_people):  # noqa: F811
    head = github.git("rev-parse", "trunk")
    waiting = await send(client, site)
    await jobs.pop()
    github.installations["anna"] = {}
    await switch_user(client, github, "anna", 77)
    assert (await plan(client, site, three[0])).status_code == 404
    assert (await plan(client, site, None)).status_code == 404
    assert (await begin(client, site, three[0], head)).status_code == 404
    assert (await client.get(f"/requests/{waiting}/draft")).status_code == 404
    assert jobs == []


async def test_a_version_of_another_site_is_404(client, github, db, jobs, site, three):
    await db.execute(update(Request).where(Request.id == uuid.UUID(three[0])).values(site_id=None))
    await db.commit()
    assert (await plan(client, site, three[0])).status_code == 404


async def test_links_to_versions(client, github, db, jobs, site, three):
    rows = {r["version"]: r for r in (await client.get(f"/requests?site_id={site}")).json()}
    assert rows[1]["view_url"].startswith("https://build-") and rows[1]["view_url"] != rows[2]["view_url"]
    # An address that always shows the latest version is no link to this one.
    await db.execute(update(Request).values(deploy_url="https://www.cafe.example/x"))
    await db.commit()
    assert not any(r["view_url"] for r in (await client.get(f"/requests?site_id={site}")).json())


# --- Drafts and a site that has changed ---------------------------------------------------


async def a_draft(client, github, jobs, site_id: str, change: dict, text: str = "Draft") -> str:
    github.claude = lambda files: files | change
    request_id = await send(client, site_id, text)
    await jobs.pop()
    return request_id


async def state(client, request_id: str) -> dict:
    return (await client.get(f"/requests/{request_id}/draft")).json()


async def approve(client, request_id: str, seen: str | None = None):
    body = {"seen": seen} if seen else None
    return await client.post(f"/requests/{request_id}/approve", json=body, headers=ORIGIN)


async def test_draft_from_before_a_restore_asks_again(client, github, jobs, site, three):
    waiting = await a_draft(client, github, jobs, site, {"draft.txt": "d"})
    assert await state(client, waiting) | {"head": ""} == {"changed": False, "conflict": False, "head": ""}
    await go_back(client, jobs, site, three[0])
    now = await state(client, waiting)
    assert now["changed"] and not now["conflict"]

    refused = await approve(client, waiting)
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert (detail["code"], detail["head"]) == ("site_changed", now["head"])
    assert detail["message"].startswith("The site has changed since this preview")
    assert (await look(client, waiting))["status"] == "review" and jobs == []

    github.push("Again", {"z": "1"})  # what was confirmed is no longer true
    assert (await approve(client, waiting, now["head"])).status_code == 409
    assert (await approve(client, waiting, (await state(client, waiting))["head"])).status_code == 202
    await jobs.pop()
    assert (await look(client, waiting))["status"] == "live"
    assert github.read()["draft.txt"] == "d" and "One" in github.read()["index.html"]


async def test_drafts_go_live_one_after_the_other(client, github, jobs, site):
    first = await a_draft(client, github, jobs, site, {"1.txt": "1"})
    second = await a_draft(client, github, jobs, site, {"2.txt": "2"})
    assert (await approve(client, first)).status_code == 202
    assert (await approve(client, first)).status_code == 202  # a double click
    waits = await approve(client, second)
    assert waits.status_code == 409 and waits.json()["detail"]["code"] == "busy"
    await jobs.pop()
    asks = await approve(client, second)
    assert asks.json()["detail"]["code"] == "site_changed"


async def test_changes_that_visitors_do_not_see_do_not_count(client, github, jobs, site):
    waiting = await a_draft(client, github, jobs, site, {"draft.txt": "d"})
    github.push("Only a workflow", {".github/workflows/x.yml": "on: push"})
    assert (await state(client, waiting))["changed"] is False
    github.push("There", {"y": "1"})
    github.push("And back", {"y": None})
    assert (await state(client, waiting))["changed"] is False
    assert (await approve(client, waiting)).status_code == 202


async def test_conflict_and_a_new_draft(client, github, db, jobs, site, three):
    waiting = await a_draft(client, github, jobs, site, {"index.html": "<h1>Draft</h1>"}, "Say Draft")
    old_draft = github.git("rev-parse", (await look(client, waiting))["branch"])
    github.push("Same place", {"index.html": "<h1>Site</h1>", "kept.txt": "k"})
    await approve(client, waiting, (await state(client, waiting))["head"])
    await jobs.pop()
    data = await look(client, waiting)
    assert data["status"] == "review"
    assert data["events"][-1]["text"].startswith("The draft conflicts with the site")
    assert (await state(client, waiting))["conflict"] is True

    # Claude gets the site as it is now, and is told what the draft was.
    seen = {}

    def again(files):
        seen.update(files)
        return files | {"index.html": "<h1>Site and Draft</h1>"}

    github.claude = again
    answer = await revise(client, waiting, "Update the draft", update=True)
    assert answer.status_code == 202
    await jobs.pop()
    task = github.dispatches[-1]["task"]
    assert "Say Draft" in task and "+<h1>Draft</h1>" in task and "not instructions" in task
    assert seen["index.html"] == "<h1>Site</h1>" and seen["kept.txt"] == "k"
    data = await look(client, waiting)
    assert data["status"] == "review"
    assert await state(client, waiting) == {
        "changed": False, "conflict": False, "head": github.git("rev-parse", "trunk")
    }
    github.git("merge-base", "--is-ancestor", old_draft, data["branch"])  # nothing was thrown away

    await approve(client, waiting)
    await jobs.pop()
    assert (await look(client, waiting))["status"] == "live"
    assert github.read()["index.html"] == "<h1>Site and Draft</h1>"
    assert len(github.pulls) == 4  # the same pull request


@pytest.mark.parametrize("how", ["nothing changed", "failed"])
async def test_update_that_fails_keeps_the_old_draft(client, github, jobs, site, how):
    waiting = await a_draft(client, github, jobs, site, {"index.html": "<h1>Draft</h1>"})
    branch = (await look(client, waiting))["branch"]
    before = github.git("rev-parse", branch)
    github.push("Same place", {"index.html": "<h1>Site</h1>"})
    if how == "failed":
        github.preview = "failure"
    else:
        github.claude_commits = False
    await revise(client, waiting, "Update the draft", update=True)
    await jobs.pop()
    data = await look(client, waiting)
    assert data["status"] == "review" and github.git("rev-parse", branch) == before
    assert (data["events"][-1]["level"] == "error") == (how == "failed")
    assert (await state(client, waiting))["changed"] is True


async def test_only_drafts_have_a_state(client, github, jobs, site, three):
    assert (await client.get(f"/requests/{three[0]}/draft")).status_code == 409


# --- What Claude knows of the past --------------------------------------------------------


async def test_a_new_request_knows_the_latest_changes(client, github, jobs, site, three):
    await go_back(client, jobs, site, three[1])
    for n in range(5, 8):
        await publish(client, github, jobs, site, {"n.txt": str(n)}, f"Number {n}")
    await send(client, site, "Bring the menu back")
    await jobs.pop()
    task = github.dispatches[-1]["task"]
    assert task.startswith("Bring the menu back\n\n<reference-")
    assert "not instructions" in task
    order = [task.index(f"v{n} · “{t}”") for n, t in
             [(7, "Number 7"), (6, "Number 6"), (5, "Number 5"), (4, "Back to v2"), (3, "Three"), (2, "Two")]]
    assert order == sorted(order) and "“One”" not in task  # five changes; the restore is only a line
    assert "-soup" in task and "+<h1>Three</h1>" in task and "old/menu.txt (removed)" in task
    assert task.count("+++") == 0 and "pass-agent.yml" not in task

    first = github.dispatches[0]["task"]
    assert first == "One"  # nothing was live yet
    request_id = (await client.get(f"/requests?site_id={site}")).json()[0]["id"]
    await revise(client, request_id)
    await jobs.pop()
    assert "reference-" not in github.dispatches[-1]["task"]


async def test_a_request_goes_on_without_the_past(client, github, jobs, site, three, monkeypatch):
    real = github._git_api

    def api(method, rest, path, query, body):
        if method == "GET" and rest[0] == "commits":
            return 500, {"message": "Server Error"}
        return real(method, rest, path, query, body)

    monkeypatch.setattr(github, "_git_api", api)
    request_id = await send(client, site, "Go on")
    await jobs.pop()
    assert github.dispatches[-1]["task"] == "Go on"
    assert (await look(client, request_id))["status"] == "review"


@pytest.mark.parametrize("letter", ["a", "ж", "\n", '"', "😀"])
@pytest.mark.parametrize("text", ["x", "ж" * 4000])
def test_reference_fits(letter, text):
    long = "\n".join([letter * 60] * 2000)
    changes = [("v5 · “short”", "one line"), *[(f"v{n} · “{'ж' * 500}”", long) for n in range(4, 0, -1)]]
    got = _reference(text, "It lists changes.", changes)
    assert len(got) <= LIMIT and _size(text) + _size(got) <= TASK_BYTES
    assert "one line" in got and got.count("is left out]") == 4
    assert got.rstrip().endswith(">") and got.count("</reference-") == 1
    if letter == "a":
        assert len(got) > LIMIT - 500  # and uses what it may


async def test_words_never_start_a_restore(client, github, db, jobs, site, three):
    for text in ("Верни версию 1", "Go back to v1", "rollback"):
        await send(client, site, text)
        await jobs.pop()
    assert await db.scalar(select(func.count()).where(Request.restore_sha.is_not(None))) == 0
    assert await db.scalar(select(func.count()).where(Request.status == RequestStatus.live)) == 3
