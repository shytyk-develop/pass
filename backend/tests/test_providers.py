"""Requests that OpenAI's Codex and Gemini work on, next to Claude's."""
import base64
import uuid

import pytest
from sqlalchemy import select, text

from app.agent_setup import WORKFLOW
from app.build_files import is_build_file
from app.claude_run import ASK_OPENAI_JOB
from app.models import AgentRun, Request
from app.providers import API_KEY, PROVIDERS, SUBSCRIPTION
from tests.conftest import alembic, connect_with_claude, create_database, database_url, log_in, repo
from tests.test_claude_runs import STAMP, agent, branch_of, look, post, revise, send
from tests.test_agent_setup import ONE_KEY, with_api_key
from tests.test_sites import ORIGIN, ask, events

pytestmark = pytest.mark.anyio

ALL = [p.id for p in PROVIDERS]
OTHERS = {"openai": "Codex", "gemini": "Gemini"}
STEPS = {
    "claude": "Run anthropics/claude-code-action@v1",
    "openai": "Run openai/codex-action@v1",
    "gemini": "Run google-github-actions/run-gemini-cli@v0.1.22",
}


@pytest.fixture
async def site(client, github, db, jobs, pauses) -> str:
    """A signed-in user's site where every provider has a key."""
    github.installations["octocat"] = {1: [repo(10, "octocat/a", branch="trunk")]}
    await log_in(client, github)
    site_id = await connect_with_claude(client, github)
    for name in OTHERS:
        assert (await confirm(client, site_id, provider=name)).status_code == 200
    return site_id


async def confirm(client, site_id: str, **body):
    return await client.post(f"/sites/{site_id}/agent/confirm", json=body, headers=ORIGIN)


async def keys(client, site_id: str) -> dict[str, tuple[bool, str | None]]:
    found = (await agent(client, site_id))["providers"]
    return {p["id"]: (p["ready"], p["problem"]) for p in found}


ALL_READY = dict.fromkeys(ALL, (True, None))


# --- The way that works -------------------------------------------------------------------


@pytest.mark.parametrize("name, agent_name", OTHERS.items())
async def test_a_request_from_start_to_live(client, github, db, jobs, site, name, agent_name):
    github.run_states = ["queued", "in_progress", "in_progress", "success"]
    github.steps = [["Run actions/checkout@v6"], ["Run actions/checkout@v6", STEPS[name]]]
    request_id = await send(client, site, provider=name)
    await jobs.pop()
    usual = next(p for p in PROVIDERS if p.id == name)
    assert github.dispatches == [
        {
            "task": "Add a button",
            "branch": branch_of(request_id),
            "provider": name,
            "auth": "api_key",
            "model": usual.model,
            "effort": usual.find(usual.model).effort,
        }
    ]
    data = await look(client, request_id)
    said = [e["text"] for e in data["events"]]
    assert data["status"] == "review"
    assert said[3:6] == [
        f"{agent_name} started working", "Repository checked out", f"{agent_name} finished working"
    ]  # fmt: skip
    assert data["events"][3]["source"] == agent_name.lower()
    assert "Claude" not in " ".join(said)

    await post(client, request_id, "approve")
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "live"


@pytest.mark.parametrize("provider", PROVIDERS, ids=ALL)
async def test_every_model_can_be_asked(client, github, jobs, site, provider):
    for model in provider.models:
        for effort in model.efforts:
            body = {"provider": provider.id, "model": model.id, "effort": effort}
            response = await ask(client, site, **body)
            assert response.status_code == 201, response.text
    assert len(jobs) == sum(len(m.efforts) for m in provider.models)


@pytest.mark.parametrize(
    "body",
    [
        {"provider": "grok"},
        {"provider": ""},
        {"provider": None},
        {"provider": "openai", "model": "sonnet"},
        {"model": "gpt-6.2-sol"},  # without a provider it is Claude
        {"provider": "openai", "model": "gpt-6.2-sol", "effort": "ultra"},
        {"provider": "gemini", "model": "gemini-4-carbon", "effort": "xhigh"},
        {"provider": "gemini", "model": "gemini-4-neon", "effort": "max"},
        {"provider": "gemini", "effort": ""},
    ],
)
async def test_what_is_not_on_the_list_is_refused(client, github, db, jobs, site, body):
    assert (await ask(client, site, **body)).status_code == 422
    assert jobs == [] and await db.scalar(select(Request.id)) is None


async def test_a_model_without_effort(client, github, jobs, site, monkeypatch):
    """There is none at the moment. It is not asked for a level, and gets none."""
    from dataclasses import replace

    from app import schemas

    plain = replace(PROVIDERS[1].models[0], id="gpt-plain", efforts=(), effort="")
    changed = replace(PROVIDERS[1], models=(plain,), model=plain.id)
    monkeypatch.setitem(schemas.BY_ID, "openai", changed)
    assert (await ask(client, site, provider="openai", effort="low")).status_code == 422
    for body in ({}, {"model": "gpt-plain", "effort": ""}):
        await send(client, site, provider="openai", **body)
        await jobs.pop()
    assert [(d["model"], d["effort"]) for d in github.dispatches] == [("gpt-plain", "")] * 2


# --- Keys ---------------------------------------------------------------------------------


async def test_the_list_says_what_a_key_costs(client, github, site):
    found = (await client.get("/agents")).json()["providers"]
    keys = {(p["id"], k["auth"]): k for p in found for k in p["keys"]}
    for one in (("claude", API_KEY), ("openai", API_KEY)):
        assert keys[one]["billing"] == "Billed to your API account"
    google = keys["gemini", API_KEY]
    assert google["billing"] == "Uses your Google API key. Paid models are billed to your account"
    assert "free tier" in google["note"] and "improve its products" in google["note"]


@pytest.mark.parametrize("name", ALL)
async def test_a_provider_without_a_key_starts_nothing(client, github, db, jobs, pauses, name):
    github.installations["octocat"] = {1: [repo(10, "octocat/a", branch="trunk")]}
    await log_in(client, github)
    site_id = await connect_with_claude(client, github)
    await db.execute(text("DELETE FROM site_keys"))
    await db.commit()
    for other in ALL:
        if other != name:
            await confirm(client, site_id, provider=other)
    refused = await ask(client, site_id, provider=name)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "agent_not_ready"
    for other in ALL:
        if other != name:
            assert (await ask(client, site_id, provider=other)).status_code == 201


async def test_claude_uses_the_key_that_was_chosen(client, github, jobs, site):
    await send(client, site)
    await jobs.pop()
    await confirm(client, site, provider="claude", auth=API_KEY)
    await send(client, site)
    await jobs.pop()
    assert [d["auth"] for d in github.dispatches] == [SUBSCRIPTION, API_KEY]


async def test_two_people_and_one_repository(client, github, db, jobs, site):
    """The file is replaced for both. The one who did not do it still pays the way they did."""
    from app.models import Site, SiteKey, User

    github.workflows["trunk"] = with_api_key(ONE_KEY)
    other = User(id=uuid.uuid4(), github_id=99, login="anna")
    db.add(other)
    await db.flush()
    theirs = Site(
        user_id=other.id, repo="octocat/a", github_repo_id=10, installation_id=1, default_branch="trunk"
    )
    db.add(theirs)
    await db.flush()
    db.add(SiteKey(site_id=theirs.id, provider="claude"))
    await db.commit()
    await db.execute(text("UPDATE site_keys SET auth = NULL WHERE provider = 'claude'"))
    await db.commit()
    await send(client, site)
    await jobs.pop()
    assert github.workflows["trunk"] == WORKFLOW and github.dispatches[0]["auth"] == API_KEY
    found = await db.scalar(select(SiteKey.auth).where(SiteKey.site_id == theirs.id))
    assert found == API_KEY


# --- Why a run failed ---------------------------------------------------------------------


ASKED = {"id": 6, "name": ASK_OPENAI_JOB, "conclusion": "success", "steps": []}


@pytest.mark.parametrize(
    "name, line, part, problem",
    [
        ("openai", "no_key", "no OpenAI API key in the repository’s secrets. Save it there as OPENAI_API_KEY", "missing"),
        ("gemini", "no_key", "no Gemini API key in the repository’s secrets. Save it there as GEMINI_API_KEY", "missing"),
        ("openai", "openai 401,invalid_api_key", "OpenAI didn’t accept the API key", "rejected"),
        ("gemini", "gemini 400,api_key_invalid", "Gemini didn’t accept the API key", "rejected"),
        ("openai", "openai 429,insufficient_quota", "Your API key is fine: check the plan", None),
        ("gemini", "gemini 429,resource_exhausted", "limit is used up", None),
        ("openai", "openai 404,model_not_found", "GPT-6.2 Sol isn’t available for your API key", None),
        ("gemini", "gemini 404,not_found", "Gemini 4 Neon isn’t available for your API key", None),
        ("openai", "openai 503,server_is_overloaded", "OpenAI is temporarily unavailable", None),
        ("gemini", "gemini 503,unavailable", "Gemini is temporarily unavailable", None),
        ("openai", "openai 200", "Couldn’t find out why Codex stopped", None),
        ("gemini", "gemini unknown", "Couldn’t find out why Gemini stopped", None),
    ],
)  # fmt: skip
async def test_reasons(client, github, jobs, site, name, line, part, problem):
    github.run_states = ["in_progress", "failure"]
    if line.startswith("openai"):  # another job has asked
        github.log = f"{STAMP}pass-reason: unknown\n"
        github.more_jobs, github.more_logs = [ASKED], {"6": f"{STAMP}pass-reason: {line}\n"}
    else:
        github.log = f"{STAMP}pass-reason: {line}\n"
    request_id = await send(client, site, provider=name)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "failed" and data["run_url"]
    assert part in data["events"][-1]["text"], data["events"][-1]["text"]

    # Only a missing or a refused key takes a confirmation back, and only its own.
    assert await keys(client, site) == ALL_READY | {name: (not problem, problem)}
    assert (await agent(client, site))["state"] == "ready"  # two others are left
    assert (await ask(client, site, provider=name)).status_code == (409 if problem else 201)


async def test_the_reason_of_the_second_job(client, github, jobs, site):
    """The agent is done, and its change is refused when it is about to be saved."""
    file = base64.b64encode(".github/workflows/evil.yml".encode()).decode()
    github.run_states = ["in_progress", "failure"]
    github.job["conclusion"] = "success"
    skipped = {"id": 6, "name": ASK_OPENAI_JOB, "conclusion": "skipped"}
    github.more_jobs = [{"id": 7, "name": "save", "conclusion": "failure"}, skipped]
    github.more_logs = {"7": f"{STAMP}pass-reason: workflow_file {file}\n"}
    request_id = await send(client, site, provider="openai")
    await jobs.pop()
    said = (await look(client, request_id))["events"][-1]["text"]
    assert said.startswith("Codex changed .github/workflows/evil.yml, so nothing was saved.")
    assert "Send the request again and ask to leave that file alone" in said
    assert await keys(client, site) == ALL_READY


@pytest.mark.parametrize(
    "word, parts",
    [
        ("agent_settings", ["changed a/b.txt", "settings of AI agents", "leave that file alone"]),
        ("git_file", ["changed a/b.txt", "leave that file alone"]),
        ("outside", ["tried to change a/b.txt outside the project"]),
        ("link", ["made a/b.txt a link", "ask for a normal file"]),
        ("secret_found", ["change to a/b.txt contained a secret", "environment variables"]),
        ("too_large", ["larger than 5 MB", "Split the task"]),
        ("too_many_files", ["more than 500 files", "Split the task"]),
        ("broken_patch", ["could not be put into the draft", "Send the request again"]),
    ],
)
async def test_every_refusal_says_what_to_do(client, github, jobs, site, word, parts):
    file = base64.b64encode(b"a/b.txt").decode()
    github.run_states, github.log = ["failure"], f"{STAMP}pass-reason: {word} {file}\n"
    request_id = await send(client, site, provider="gemini")
    await jobs.pop()
    said = (await look(client, request_id))["events"][-1]["text"]
    for part in ("Gemini", "nothing was saved", *parts):
        assert part in said
    assert await keys(client, site) == ALL_READY


@pytest.mark.parametrize("name", [b"a\x1b[31m\nb\xe2\x80\xaec", b"\xff\xfe", b"a" * 5000])
async def test_a_strange_file_name_is_harmless(client, github, jobs, site, name):
    file = base64.b64encode(name).decode()
    github.run_states, github.log = ["failure"], f"{STAMP}pass-reason: workflow_file {file}\n"
    request_id = await send(client, site)
    await jobs.pop()
    said = (await look(client, request_id))["events"][-1]["text"]
    assert said.isprintable() and len(said) < 500


async def test_too_long_names_who_worked(client, github, jobs, site):
    github.run_states = ["in_progress", "timed_out"]
    request_id = await send(client, site, provider="openai")
    await jobs.pop()
    assert (await look(client, request_id))["events"][-1]["text"].startswith("Codex worked for more")


# --- What works the same with everyone ----------------------------------------------------


@pytest.mark.parametrize("name", ALL)
async def test_nothing_changed(client, github, jobs, site, name):
    github.claude_commits = False
    request_id = await send(client, site, provider=name)
    await jobs.pop()
    data = await look(client, request_id)
    assert (data["status"], data["events"][-1]["text"]) == ("unchanged", "Nothing changed")


@pytest.mark.parametrize("name", ALL)
async def test_stop(client, github, jobs, site, name, monkeypatch):
    request_id = await send(client, site, provider=name)

    async def pause():
        await post(client, request_id, "stop")

    monkeypatch.setattr("app.worker._pause", pause)
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "stopped"
    assert github.cancels[0] == (900, "cancel")


async def test_a_draft_goes_from_one_to_the_next(client, github, db, jobs, site):
    request_id = await send(client, site)
    await jobs.pop()
    for name in ("openai", "gemini"):
        assert (await revise(client, request_id, f"for {name}", provider=name)).status_code == 202
        await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "review"
    assert [(r["provider"], r["drafted"]) for r in data["runs"]] == [(n, True) for n in ALL]
    assert [d["provider"] for d in github.dispatches] == ALL
    assert len({d["branch"] for d in github.dispatches}) == 1
    assert "for openai" in github.dispatches[-1]["task"]


async def test_the_history_names_who_made_the_draft(client, github, db, jobs, site):
    async def row() -> tuple:
        [found] = (await client.get(f"/requests?site_id={site}")).json()
        return found["provider"], found["model"]

    request_id = await send(client, site, provider="openai", model="gpt-6-luna")
    assert await row() == ("openai", "gpt-6-luna")  # at work on the first draft
    await jobs.pop()
    github.run_states = ["failure"]
    await revise(client, request_id, provider="gemini")
    await jobs.pop()
    assert await row() == ("openai", "gpt-6-luna")  # Gemini has not changed it
    github.run_states = ["success"]
    await revise(client, request_id, provider="gemini")
    await jobs.pop()
    assert await row() == ("gemini", "gemini-4-neon")


async def test_old_requests_are_claudes(client, github, db, jobs, site):
    request_id = await send(client, site)
    await jobs.pop()
    await db.execute(text("UPDATE agent_runs SET model = NULL, effort = NULL"))
    await db.commit()
    [found] = (await client.get(f"/requests?site_id={site}")).json()
    assert (found["provider"], found["model"]) == ("claude", None)
    assert (await look(client, request_id))["runs"][0]["provider"] == "claude"


# --- Build files --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path, expected",
    [
        ("package.json", True),
        ("apps/web/package.json", True),
        ("pnpm-lock.yaml", True),
        ("yarn.lock", True),
        ("bun.lockb", True),
        ("next.config.ts", True),
        ("vite.config.mjs", True),
        ("tsconfig.json", True),
        ("tsconfig.build.json", True),
        ("vercel.json", True),
        ("Dockerfile", True),
        (".npmrc", True),
        (".github/actions/build/action.yml", True),
        ("_config.yml", True),
        ("index.html", False),
        ("app/page.tsx", False),
        ("content/package.json.md", False),
        ("src/config.ts", False),
        ("data/products.json", False),
        ("public/robots.txt", False),
    ],
)
def test_build_files(path, expected):
    assert is_build_file(path) is expected


async def test_changes_say_which_files_are_for_the_build(client, github, jobs, site, monkeypatch):
    from app.github import GitHubClient

    one = {"additions": 1, "deletions": 0}
    names = [("app/page.tsx", None), ("package.json", None), ("old.txt", "vite.config.js")]
    files = [{"filename": n, "previous_filename": p, **one} for n, p in names]

    async def compare(self, base, head):
        return {"files": files}

    request_id = await send(client, site)
    await jobs.pop()
    monkeypatch.setattr(GitHubClient, "compare", compare)
    found = (await client.get(f"/requests/{request_id}/changes")).json()
    assert [f["build"] for f in found] == [False, True, True]


# --- The migration ------------------------------------------------------------------------


async def test_what_was_confirmed_stays(anyio_backend):
    from sqlalchemy.ext.asyncio import create_async_engine

    create_database("providers")
    alembic("upgrade", "0008", database="providers")
    engine = create_async_engine(database_url("providers"))
    user, ready, rejected, fresh, request = (uuid.uuid4() for _ in range(5))
    add_site = text(
        "INSERT INTO sites (id, user_id, repo, github_repo_id, installation_id, default_branch, "
        "agent_confirmed_at, agent_problem) VALUES (:i, :u, 'o/r', :n, 1, 'main', "
        "CAST(:at AS timestamptz), :p)"
    )
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text("INSERT INTO users (id, github_id, login) VALUES (:i, 1, 'o')"), {"i": user}
            )
            from datetime import datetime, timezone

            when = datetime(2026, 1, 2, tzinfo=timezone.utc)
            for n, (site_id, at, problem) in enumerate(
                [(ready, when, None), (rejected, None, "rejected"), (fresh, None, None)]
            ):
                row = {"i": site_id, "u": user, "n": n, "at": at, "p": problem}
                await conn.execute(add_site, row)
            await conn.execute(
                text("INSERT INTO requests (id, site_id, text, status) VALUES (:i, :s, 'x', 'live')"),
                {"i": request, "s": ready},
            )
            await conn.execute(
                text(
                    "INSERT INTO agent_runs (id, request_id, text, model, effort) "
                    "VALUES (:i, :r, 'x', 'opus', 'high')"
                ),
                {"i": uuid.uuid4(), "r": request},
            )

        async def rows(query: str) -> list[tuple]:
            async with engine.connect() as conn:
                return [tuple(r) for r in await conn.execute(text(query))]

        sites = "SELECT id, agent_confirmed_at, agent_problem FROM sites ORDER BY github_repo_id"
        before = await rows(sites)
        alembic("upgrade", "head", database="providers")
        assert await rows(sites) == before  # nothing is deleted
        kept = await rows("SELECT site_id, provider, auth, confirmed_at, problem FROM site_keys")
        assert sorted(kept, key=str) == sorted(
            [(ready, "claude", None, when, None), (rejected, "claude", None, None, "rejected")], key=str
        )
        runs = "SELECT provider, model, effort FROM agent_runs"
        assert await rows(runs) == [("claude", "opus", "high")]
        alembic("downgrade", "0008", database="providers")
        assert await rows(sites) == before
        assert await rows("SELECT model, effort FROM agent_runs") == [("opus", "high")]
    finally:
        await engine.dispose()


def test_runs_have_room_for_every_name():
    for column, names in (
        (AgentRun.provider, ALL),
        (AgentRun.model, [m.id for p in PROVIDERS for m in p.models]),
    ):
        assert max(map(len, names)) <= column.type.length
