"""From a request to a draft: Claude's runs in GitHub Actions, and what can go wrong with them."""
import asyncio
import json
import re
import shutil
import subprocess
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select, update

from app import jobs as app_jobs
from app.agent_setup import OAUTH_SECRET, WORKFLOWS
from app.auth import get_github_token
from app.claude_run import MISSING_TOKEN, REASONS, UNKNOWN, reason_in
from app.config import get_settings
from app.github import GitHubClient, GitHubError
from app.models import AgentRun, ClaudeEffort, ClaudeModel, GitHubToken, Request, RequestStatus, Site
from app.worker import run_request_job
from tests.conftest import connect_with_claude, log_in, repo
from tests.test_agent_setup import CHECKS, EDITED, OLD, TEMPLATE, with_api_key
from tests.test_sites import ORIGIN, ask, connect, events, switch_user

pytestmark = pytest.mark.anyio

STAMP = "2026-01-01T10:02:03.1234567Z "


@pytest.fixture
async def site(client, github, db, jobs, pauses) -> str:
    """A signed-in user's site where Claude is ready."""
    github.installations["octocat"] = {1: [repo(10, "octocat/a", branch="trunk")]}
    await log_in(client, github)
    return await connect_with_claude(client, github)


async def send(client, site_id: str, text: str = "Add a button", **extra) -> str:
    response = await ask(client, site_id, text, **extra)
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "queued"
    return response.json()["id"]


async def revise(client, request_id: str, text: str = "Make it bigger", **extra):
    path = f"/requests/{request_id}/revise"
    return await client.post(path, json={"text": text, **extra}, headers=ORIGIN)


async def post(client, request_id: str, action: str):
    return await client.post(f"/requests/{request_id}/{action}", headers=ORIGIN)


async def look(client, request_id: str) -> dict:
    return (await client.get(f"/requests/{request_id}")).json()


async def draft(client, jobs, site_id: str) -> str:
    """A request whose draft waits for review."""
    request_id = await send(client, site_id)
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "review"
    return request_id


def branch_of(request_id: str) -> str:
    return f"pass/req-{uuid.UUID(request_id).hex[:12]}"


async def agent(client, site_id: str) -> dict:
    return (await client.get(f"/sites/{site_id}/agent")).json()


# --- The way that works -------------------------------------------------------------------


async def test_request_becomes_a_draft_and_ships(client, github, db, jobs, site, pauses):
    request_id = await send(client, site)
    await jobs.pop()
    ready = await look(client, request_id)
    assert (ready["status"], ready["preview_url"]) == ("review", "https://a.example")
    assert ready["run_url"] == "https://github.com/o/r/actions/runs/900"
    assert github.dispatches == [
        {"task": "Add a button", "branch": branch_of(request_id), "model": "sonnet", "effort": "medium"}
    ]
    assert [e["text"] for e in ready["events"]] == [
        "New request · “Add a button”",
        f"Creating branch {branch_of(request_id)} from trunk",
        "Started a run in GitHub Actions · https://github.com/o/r/actions/runs/900",
        "Claude started working",
        f"Committed commit- to {branch_of(request_id)}",
        "Preview ready",
    ]
    run = await db.scalar(select(AgentRun))
    assert (run.workflow_run_id, run.base_sha, run.commit_sha) == (900, "trunk-sha", "commit-900")

    await post(client, request_id, "approve")
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "live"
    assert "Merged PR #7 into trunk · merge-s" in await events(db, request_id)
    assert pauses and min(pauses) >= 5  # GitHub is not asked more often


async def test_progress_is_reported_as_it_happens(client, github, db, jobs, site, pauses):
    checkout, claude = "Run actions/checkout@v6", "Run anthropics/claude-code-action@v1"
    github.run_states = ["queued", *["in_progress"] * 4, "success"]
    github.steps = [["Set up job"], ["Set up job", checkout], [checkout], [checkout, claude]]
    github.preview_states = ["queued", "in_progress"]
    request_id = await draft(client, jobs, site)
    first = [
        "Claude started working",
        "Repository checked out",
        "Claude finished working",
        f"Committed commit- to {branch_of(request_id)}",
        "Preview deployment started · vercel",
        "Preview ready",
    ]
    assert (await events(db, request_id))[3:] == first

    # A change to the draft is a run of its own, and tells the same again.
    github.run_states = ["in_progress", "success"]
    github.steps = [[checkout]]
    assert (await revise(client, request_id)).status_code < 300
    await jobs.pop()
    assert (await events(db, request_id)).count("Repository checked out") == 2


async def test_progress_is_not_repeated_after_a_restart(client, github, db, jobs, site, pauses):
    github.run_states = ["in_progress"]
    github.steps = [["Run actions/checkout@v6"]] * 3
    request_id = await send(client, site)

    async def cut_off(*args) -> None:
        raise asyncio.CancelledError

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.worker._pause", cut_off)
        with pytest.raises(asyncio.CancelledError):
            await jobs.pop()
    github.runs[900]["states"] = ["in_progress", "success"]
    await run_request_job(uuid.UUID(request_id))
    said = await events(db, request_id)
    assert said.count("Repository checked out") == 1 and said[-1] == "Preview ready"


async def test_unreadable_steps_do_not_fail_a_request(
    client, github, db, jobs, site, pauses, monkeypatch
):
    async def refuse(self, run_id):
        raise GitHubError("no", status=403)

    monkeypatch.setattr(GitHubClient, "list_run_jobs", refuse)
    await draft(client, jobs, site)


async def test_without_claude_nothing_is_started(client, github, db, jobs, site):
    github.workflows["trunk"] = WORKFLOWS[OAUTH_SECRET].replace("--max-turns 30", "--max-turns 5")
    response = await ask(client, site)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "agent_not_ready"
    assert await db.scalar(select(func.count()).select_from(Request)) == 0
    assert jobs == [] and github.dispatches == []


async def test_every_job_uses_its_own_site_and_token(
    client, github, db, jobs, pauses, monkeypatch
):
    """Two people, two repositories, and a token that is renewed in the middle of a run."""
    monkeypatch.setattr(get_settings(), "allowed_github_logins", "octocat,anna")
    github.installations = {
        "octocat": {1: [repo(10, "octocat/site", branch="trunk")]},
        "anna": {2: [repo(20, "anna/shop", branch="trunk")]},
    }
    await log_in(client, github)
    await send(client, await connect_with_claude(client, github))
    await switch_user(client, github, "anna", 77)
    request_id = await send(client, await connect_with_claude(client, github, 20, 2))
    user_id = await db.scalar(select(Site.user_id).where(Site.repo == "anna/shop"))
    await db.commit()
    first, second = jobs
    jobs.clear()

    advance = github._advance

    def expire_then_advance(run):
        github.renew = True
        advance(run)

    monkeypatch.setattr(github, "_advance", expire_then_advance)
    renewed = []

    async def pause():
        if not renewed:
            renewed.append(True)
            await db.execute(
                update(GitHubToken)
                .where(GitHubToken.user_id == user_id)
                .values(access_token_expires_at=datetime.now(timezone.utc))
            )
            await db.commit()
            await get_github_token(user_id)  # another request of hers: this ends the old token

    monkeypatch.setattr("app.worker._pause", pause)
    github.calls.clear()
    await second
    assert renewed
    assert {(login, path.split("/")[2]) for login, _, path in github.calls} == {("anna", "anna")}
    assert (await look(client, request_id))["preview_url"] == "https://shop.example"

    github.calls.clear()
    github.refresh_token = "ghr_secret1"  # the fake remembers one refresh token
    await first
    owners = {(login, path.split("/")[2]) for login, _, path in github.calls}
    assert owners == {("octocat", "octocat")}


async def test_nothing_changed(client, github, jobs, site):
    github.claude_commits = False
    request_id = await send(client, site)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "unchanged" and data["preview_url"] is None
    last = data["events"][-1]
    assert (last["text"], last["level"]) == ("Nothing changed", "info")  # not an error


async def test_nothing_changed_keeps_the_draft(client, github, jobs, site):
    request_id = await draft(client, jobs, site)
    github.claude_commits = False
    await revise(client, request_id)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "review"
    assert (data["events"][-1]["text"], data["events"][-1]["level"]) == ("Nothing changed", "info")


async def test_failed_preview(client, github, jobs, site):
    github.preview = "failure"
    request_id = await send(client, site)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "failed"
    assert "Preview deployment failed" in data["events"][-1]["text"]


# --- Why a run failed ---------------------------------------------------------------------

NO_TOKEN_LOG = (
    f"{STAMP}##[error]Action failed with error: Environment variable validation failed:\n"
    "  - Either ANTHROPIC_API_KEY, CLAUDE_CODE_OAUTH_TOKEN, or workload identity is required\n"
    f"{STAMP}pass-reason: unknown\n"
)


@pytest.mark.parametrize(
    "log, words, problem",
    [
        (NO_TOKEN_LOG, "no Claude token", "missing"),
        (f"{STAMP}pass-reason: authentication_failed", "didn’t accept the token", "rejected"),
        (f"{STAMP}pass-reason: rate_limit\r\n", "usage limit", None),
        (f"{STAMP}pass-reason: billing_error", "billing", None),
        (f"{STAMP}pass-reason: error_max_turns", "too big", None),
        (f"{STAMP}pass-reason: secret_found", "contained a secret, so nothing was saved", None),
        (f"{STAMP}pass-reason: overloaded", "temporarily", None),
        (f"{STAMP}pass-reason: server_error", "temporarily", None),
        (f"{STAMP}pass-reason: account_on_hold", UNKNOWN, None),
        (f"{STAMP}pass-reason: unknown", UNKNOWN, None),
        ("", UNKNOWN, None),
    ],
)
async def test_reasons(client, github, jobs, site, log, words, problem):
    github.run_states, github.log = ["in_progress", "failure"], log
    request_id = await send(client, site)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "failed" and data["run_url"]
    assert data["events"][-1]["level"] == "error" and words in data["events"][-1]["text"]

    # Only a missing or a rejected token takes the confirmation back.
    now = await agent(client, site)
    assert (now["state"], now["problem"]) == ("needs_token" if problem else "ready", problem)
    if problem:
        assert (await ask(client, site)).status_code == 409
        again = await client.post(f"/sites/{site}/agent/confirm", headers=ORIGIN)
        assert (again.json()["state"], again.json()["problem"]) == ("ready", None)


async def test_token_confirmed_after_the_run_started_is_kept(client, github, db, jobs, site):
    github.run_states, github.log = ["failure"], f"{STAMP}pass-reason: authentication_failed"
    await send(client, site)
    later = datetime.now(timezone.utc) + timedelta(minutes=5)
    await db.execute(update(Site).values(agent_confirmed_at=later))
    await db.commit()
    await jobs.pop()
    assert (await agent(client, site))["state"] == "ready"


def test_only_the_steps_own_line_counts():
    script = f'{STAMP}  echo "pass-reason: ${{reason:-unknown}}"\n'
    prompt = f"{STAMP}  prompt: say pass-reason: authentication_failed\n"
    task = f"{prompt}{STAMP}pass-reason: rate_limit\n"
    assert reason_in(task + script + f"{STAMP}pass-reason: overloaded\n") == REASONS["overloaded"]
    assert reason_in(script).text == UNKNOWN
    assert reason_in(f"{STAMP}  prompt: Environment variable validation failed\n").text == UNKNOWN
    assert reason_in(NO_TOKEN_LOG) == MISSING_TOKEN


@pytest.mark.parametrize(
    "conclusion, minutes, words",
    [
        ("cancelled", 3, "cancelled on GitHub"),
        ("cancelled", 20, "more than 20 minutes"),
        ("timed_out", 20, "more than 20 minutes"),
        ("startup_failure", 0, UNKNOWN),
    ],
)
async def test_cancelled_and_too_long(client, github, jobs, site, conclusion, minutes, words):
    github.run_states = ["in_progress", conclusion]
    github.job["completed_at"] = f"2026-01-01T10:{minutes:02}:01Z"
    request_id = await send(client, site)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "failed" and words in data["events"][-1]["text"]


async def test_unreadable_log_is_no_reason(client, github, jobs, site):
    github.run_states, github.log_status = ["failure"], 410
    request_id = await send(client, site)
    await jobs.pop()
    assert (await look(client, request_id))["events"][-1]["text"] == UNKNOWN
    assert (await agent(client, site))["state"] == "ready"


@pytest.mark.parametrize(
    "status, message, words",
    [
        (403, "Resource not accessible by integration", "Actions permission"),
        (422, "Workflow is disabled", "Workflow is disabled"),
    ],
)
async def test_github_refuses_to_start(client, github, jobs, site, pauses, status, message, words):
    github.dispatch_answers = [httpx.Response(status, json={"message": message})]
    request_id = await send(client, site)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "failed" and words in data["events"][-1]["text"]
    assert data["run_url"] is None and github.runs == {}
    assert pauses == []  # trying again would not help


NOT_SEEN_YET = [
    (404, "Not Found"),
    (422, 'Unexpected inputs provided: ["model"]'),
    (422, "Workflow does not have 'workflow_dispatch' trigger"),
]


async def test_github_needs_time_to_see_the_file(client, github, jobs, site, pauses):
    github.dispatch_answers = [httpx.Response(s, json={"message": m}) for s, m in NOT_SEEN_YET]
    request_id = await send(client, site)
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "review"
    assert len(github.dispatches) == 1 and pauses[:3] == [5, 5, 5]


@pytest.mark.parametrize("status, message", NOT_SEEN_YET)
async def test_github_never_sees_the_file(client, github, jobs, site, pauses, status, message):
    refusal = httpx.Response(status, json={"message": message})
    github.dispatch_answers = [refusal] * 6
    request_id = await send(client, site)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "failed" and data["events"][-1]["level"] == "error"
    assert github.dispatch_answers == [] and github.runs == {} and pauses == [5] * 5


async def test_stop_while_github_does_not_see_the_file(client, github, jobs, site, monkeypatch):
    github.dispatch_answers = [httpx.Response(404, json={"message": "Not Found"})] * 6
    request_id = await send(client, site)

    async def pause():
        await post(client, request_id, "stop")

    monkeypatch.setattr("app.worker._pause", pause)
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "stopped"
    assert len(github.dispatch_answers) == 5 and github.runs == {}


async def test_signed_out_of_github(client, github, db, jobs, site):
    request_id = await send(client, site)
    past = datetime.now(timezone.utc)
    await db.execute(
        update(GitHubToken).values(access_token_expires_at=past, refresh_token_expires_at=past)
    )
    await db.commit()
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "failed" and "sign in again" in data["events"][-1]["text"]


def _reason_step(messages, tmp_path) -> str:
    """Run the shell script of the workflow's step on Claude's output file."""
    step = WORKFLOWS[OAUTH_SECRET].split("name: Tell Pass why Claude stopped")[1]
    script = re.search(r"run: \|\n((?: {10}.*\n)+)", step).group(1)
    if messages is not None:
        (tmp_path / "claude-execution-output.json").write_text(json.dumps(messages))
    env = {"RUNNER_TEMP": str(tmp_path), "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}
    shell = ["bash", "-e", "-c", script]
    return subprocess.run(shell, env=env, capture_output=True, text=True, check=True).stdout


@pytest.mark.skipif(not shutil.which("jq"), reason="jq is not installed")
@pytest.mark.parametrize(
    "messages, reason",
    [
        ([{"type": "assistant", "error": "rate_limit"}, {"type": "result"}], "rate_limit"),
        ([{"type": "result", "subtype": "error_max_turns"}], "error_max_turns"),
        ([], "unknown"),
        (None, "unknown"),
    ],
)
def test_the_workflow_prints_the_reason(messages, reason, tmp_path):
    assert _reason_step(messages, tmp_path) == f"pass-reason: {reason}\n"


# --- Nothing secret is saved --------------------------------------------------------------


def _save_step(tmp_path, change) -> tuple[subprocess.CompletedProcess, bool]:
    """Run the workflow's last step on a repository after `change`. Also: was anything pushed?"""
    step = WORKFLOWS[OAUTH_SECRET].split("name: Save changes to the draft branch")[1]
    script = re.search(r"run: \|\n((?: {10}.*\n?)+)", step).group(1)
    script = "\n".join(line[10:] for line in script.splitlines())
    work, origin, temp = tmp_path / "work", tmp_path / "origin.git", tmp_path / "temp"
    temp.mkdir()
    env = {
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(temp),
        "RUNNER_TEMP": str(temp),
        "BRANCH": "pass/req-1",
        "GITHUB_ACTOR": "octocat",
        "GITHUB_ACTOR_ID": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
    }

    def git(*args, cwd=work):
        who = ["-c", "user.name=a", "-c", "user.email=a@example.com"]
        return subprocess.run(
            ["git", *who, *args], cwd=cwd, env=env, check=True, capture_output=True, text=True
        ).stdout

    git("init", "-q", "--bare", str(origin), cwd=tmp_path)
    git("init", "-q", str(work), cwd=tmp_path)
    (work / "old.txt").write_text(f"an example that was there: {FAKE_TOKEN}\nsecond line\n")
    git("add", "-A")
    git("commit", "-q", "-m", "start")
    git("remote", "add", "origin", str(origin))
    change(work)
    done = subprocess.run(
        ["bash", "-e", "-c", script], cwd=work, env=env, capture_output=True, text=True
    )
    return done, "pass/req-1" in git("branch", "--list", "pass/*", cwd=origin)


FAKE_TOKEN = "ghp_" + "a1B2" * 9
SECRETS = [prefix + "a1B2" * 9 for prefix in ("sk-ant-", "ghp_", "gho_", "ghs_", "ghu_")]
SECRETS.append("github_pat_" + "a1B2" * 9)


@pytest.mark.parametrize("secret", SECRETS)
def test_a_change_with_a_token_is_not_saved(tmp_path, secret):
    done, pushed = _save_step(
        tmp_path, lambda work: (work / "new.js").write_text(f'x\nconst key = "{secret}";\n')
    )
    assert done.returncode == 1 and not pushed
    assert done.stdout.splitlines()[-1] == "pass-reason: secret_found"
    assert secret not in done.stdout + done.stderr
    assert "a1B2" not in done.stdout + done.stderr
    assert [f.name for f in (tmp_path / "temp").iterdir()] == []


@pytest.mark.parametrize("how", ["binary", "gitattributes", "file name", "ignored by diff"])
def test_a_token_cannot_hide(tmp_path, how):
    def change(work):
        if how == "binary":
            (work / "a.bin").write_bytes(b"\x00\xff\xfe " + SECRETS[0].encode() + b"\x00")
        elif how == "file name":
            (work / f"{SECRETS[1]}.txt").write_text("x\n")
        else:
            rule = "-diff" if how == "gitattributes" else "binary"
            (work / ".gitattributes").write_text(f"*.js {rule}\n")
            (work / "a.js").write_text(SECRETS[3])

    done, pushed = _save_step(tmp_path, change)
    assert "pass-reason: secret_found" in done.stdout and not pushed
    assert "a1B2" not in done.stdout + done.stderr


@pytest.mark.parametrize(
    "change",
    [
        lambda work: (work / "new.js").write_text("keys start with sk-ant- or ghp_, as ghp_…\n"),
        lambda work: (work / "old.txt").write_text("second line\n"),  # takes a token out
        lambda work: (work / "old.txt").write_text(f"an example that was there: {FAKE_TOKEN}\n2\n"),
    ],
)
def test_other_changes_are_saved(tmp_path, change):
    done, pushed = _save_step(tmp_path, change)
    assert (done.returncode, pushed) == (0, True), done.stdout + done.stderr


def test_claude_stays_in_the_project():
    for workflow in WORKFLOWS.values():
        args = workflow.split("claude_args: |\n")[1].split("\n\n")[0]
        flags = dict(line.split(" ", 1) for line in map(str.strip, args.splitlines()))
        assert flags["--tools"] == "Read,Edit,Write,Glob,Grep"
        denied = flags["--disallowedTools"].strip('"').split(",")
        assert denied == ["Bash", "WebFetch", "WebSearch", "Read(./.git/**)"]
        assert json.loads(flags["--settings"].strip("'"))["permissions"] == {
            "blockReadsOutsideWorkingDirectories": True,
            "blockWritesOutsideWorkingDirectories": True,
        }
        # Read without a path would open every file on the runner.
        assert "--allowedTools" not in flags


async def test_a_secret_keeps_the_draft_before_it(client, github, jobs, site):
    request_id = await draft(client, jobs, site)
    github.run_states, github.log = ["failure"], f"{STAMP}pass-reason: secret_found\n"
    await revise(client, request_id)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "review"
    text = "Claude’s change contained a secret, so nothing was saved"
    assert data["events"][-1]["text"] == text
    assert (await agent(client, site))["state"] == "ready"


# --- Our file is brought up to date before a run ------------------------------------------


@pytest.mark.parametrize("content", [*OLD, with_api_key(OLD[0])])
async def test_old_file_is_updated_first(client, github, db, jobs, site, content):
    github.workflows["trunk"] = content
    request_id = await send(client, site)
    assert github.setup_pulls == {}  # not while the person waits for an answer
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "review"
    expected = TEMPLATE if content in OLD else with_api_key(TEMPLATE)
    assert github.workflows["trunk"] == expected
    assert github.setup_pulls == {50: "merged"} and len(github.dispatches) == 1
    assert "Updated Pass’s file in the repository" in await events(db, request_id)

    github.workflows["trunk"] = content  # and before a change to the draft
    await revise(client, request_id)
    await jobs.pop()
    assert github.workflows["trunk"] == expected and len(github.dispatches) == 2


async def test_two_requests_update_it_once(client, github, jobs, site):
    github.workflows["trunk"] = OLD[2]
    ids = [await send(client, site), await send(client, site)]
    await asyncio.gather(jobs.pop(), jobs.pop())
    assert [(await look(client, i))["status"] for i in ids] == ["review", "review"]
    assert github.setup_pulls == {50: "merged"} and len(github.dispatches) == 2


async def test_blocked_update_is_explained(client, github, jobs, site):
    request_id = await draft(client, jobs, site)
    github.workflows["trunk"], github.protected = OLD[2], CHECKS
    await revise(client, request_id)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "review"  # the draft stays
    for part in ("Required status check", "https://github.com/octocat/a/pull/50"):
        assert part in data["events"][-1]["text"]
    assert len(github.dispatches) == 1
    assert (await agent(client, site))["state"] == "blocked"

    github.protected = ""  # the checks are done: the next try gets it in
    await revise(client, request_id)
    await jobs.pop()
    assert github.setup_pulls == {50: "merged"} and len(github.dispatches) == 2


async def test_changed_file_is_not_run(client, github, jobs, site):
    request_id = await send(client, site)
    github.workflows["trunk"] = EDITED  # after the request was accepted
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "failed" and "differs from Pass’s" in data["events"][-1]["text"]
    assert github.dispatches == [] and github.workflows == {"trunk": EDITED}
    assert (await ask(client, site)).json()["detail"]["code"] == "agent_not_ready"


# --- Exactly one run, also after a restart ------------------------------------------------


async def test_lost_answer_finds_the_run(client, github, jobs, site):
    github.answer_lost = httpx.ReadTimeout("no answer")
    github.start_run("pass/req-000000000000")  # somebody else's
    request_id = await send(client, site)
    await jobs.pop()
    data = await look(client, request_id)
    assert (data["status"], data["run_url"][-3:]) == ("review", "901")
    assert len(github.dispatches) == 1


async def test_restart_while_starting_finds_the_run(client, github, jobs, site):
    github.answer_lost = asyncio.CancelledError()  # the server dies before it hears back
    request_id = await send(client, site)
    with pytest.raises(asyncio.CancelledError):
        await jobs.pop()
    await app_jobs.pick_up()
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "review"
    assert len(github.dispatches) == 1


async def test_failed_start_is_tried_again(client, github, jobs, site):
    github.dispatch_answers = [httpx.ConnectError("no route"), httpx.Response(502, text="oops")]
    request_id = await send(client, site)
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "review"
    assert len(github.dispatches) == 1


async def _interrupt(github, monkeypatch, job, when) -> None:
    """Let the server die in the middle of the job, at the first wait for which `when()` holds."""
    task = asyncio.ensure_future(job)

    async def pause():
        await asyncio.sleep(0)
        if when():
            task.cancel()
            await asyncio.sleep(0)

    with monkeypatch.context() as patch:
        patch.setattr("app.worker._pause", pause)
        with pytest.raises(asyncio.CancelledError):
            await task


@pytest.mark.parametrize("status", ["queued", "in_progress", "completed"])
async def test_restart_carries_on_with_the_same_run(
    client, github, db, jobs, site, monkeypatch, status
):
    if status == "completed":
        github.preview = "pending"  # Claude is done, Vercel is not
    request_id = await send(client, site)
    await _interrupt(
        github, monkeypatch, jobs.pop(), lambda: github.runs[900]["status"] == status
    )
    assert (await look(client, request_id))["status"] in ("queued", "working", "building")

    github.preview = "success"
    await app_jobs.pick_up()  # what the next server does first
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "review"
    assert len(github.dispatches) == 1 and jobs == []
    texts = await events(db, request_id)
    assert len(texts) == len(set(texts))  # nothing is said twice


async def test_killed_server_is_replaced_after_a_while(client, github, db, jobs, site):
    request_id = await send(client, site)
    jobs.pop().close()
    other = uuid.uuid4()

    async def claimed_until(delta: timedelta):
        until = datetime.now(timezone.utc) + delta
        await db.execute(update(Request).values(watched_by=other, watched_until=until))
        await db.commit()

    await claimed_until(timedelta(seconds=30))
    await client.get(f"/requests?site_id={site}")
    assert jobs == []
    await app_jobs.run(uuid.UUID(request_id))  # refused: the other server may be alive
    assert github.dispatches == []

    await claimed_until(timedelta(seconds=-1))
    await client.get(f"/requests?site_id={site}")
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "review"


async def test_two_servers_start_one_run(client, github, jobs, site):
    request_id = await send(client, site)
    await asyncio.gather(jobs.pop(), app_jobs.run(uuid.UUID(request_id)))
    assert len(github.dispatches) == 1
    assert (await look(client, request_id))["status"] == "review"


async def test_restart_during_shipping(client, github, db, jobs, site, monkeypatch):
    request_id = await draft(client, jobs, site)
    await post(client, request_id, "approve")
    github.preview = "pending"
    await _interrupt(github, monkeypatch, jobs.pop(), lambda: github.merged)
    assert (await look(client, request_id))["status"] == "deploying"

    github.preview = "failure"
    await app_jobs.pick_up()
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "failed"  # merged: not back to review
    assert (await events(db, request_id)).count("Merged PR #7 into trunk · merge-s") == 1

    github.preview = "success"
    await post(client, request_id, "approve")
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "live"


async def test_requests_from_before_claude_end(client, github, db, jobs, site):
    db.add(Request(site_id=uuid.UUID(site), text="old", status=RequestStatus.building))
    await db.commit()
    await app_jobs.pick_up()
    await jobs.pop()
    history = (await client.get(f"/requests?site_id={site}")).json()
    assert [r["status"] for r in history] == ["failed"]


# --- Changing a draft ---------------------------------------------------------------------


async def test_revision_works_in_the_same_branch(client, github, db, jobs, site):
    request_id = await draft(client, jobs, site)
    for text in ("Make it bigger", "Now blue"):
        assert (await revise(client, request_id, text)).json()["status"] == "queued"
        await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "review" and data["run_url"].endswith("/902")
    assert {d["branch"] for d in github.dispatches} == {branch_of(request_id)}
    last = github.dispatches[-1]["task"]
    assert [last.index(t) for t in ("Add a button", "Make it bigger", "Now blue")] == sorted(
        last.index(t) for t in ("Add a button", "Make it bigger", "Now blue")
    )
    assert len((await client.get(f"/requests?site_id={site}")).json()) == 1
    assert await db.scalar(select(Request.draft_sha)) == "commit-902"


async def test_failed_revision_keeps_the_draft(client, github, db, jobs, site):
    request_id = await draft(client, jobs, site)
    github.preview = "failure"  # Claude saved a commit, but it does not build
    await revise(client, request_id)
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "review" and data["events"][-1]["level"] == "error"
    assert github.branches[branch_of(request_id)] == "commit-900"  # the earlier draft again

    github.preview = "success"
    await revise(client, request_id, "Try again")
    await jobs.pop()
    assert "Make it bigger" not in github.dispatches[-1]["task"]  # that one is not in the draft


async def test_only_a_draft_can_be_revised(client, github, jobs, site):
    request_id = await send(client, site)
    assert (await revise(client, request_id)).status_code == 409
    await jobs.pop()
    first, second = await asyncio.gather(revise(client, request_id), revise(client, request_id))
    assert sorted([first.status_code, second.status_code]) == [202, 409]
    assert len(jobs) == 1
    assert (await post(client, request_id, "approve")).status_code == 409


async def test_only_the_previewed_commit_ships(client, github, jobs, site):
    request_id = await draft(client, jobs, site)
    github.branches[branch_of(request_id)] = "pushed-later"
    await post(client, request_id, "approve")
    await jobs.pop()
    data = await look(client, request_id)
    assert data["status"] == "review" and not github.merged
    assert "not in the preview" in data["events"][-1]["text"]


# --- The model ----------------------------------------------------------------------------


def test_the_workflow_offers_the_same_models():
    for workflow in WORKFLOWS.values():
        options = re.search(r"options: \[(.+)\]", workflow).group(1).split(", ")
        assert options == [m.value for m in ClaudeModel]
        levels = re.findall(r"options: \[(.+)\]", workflow)[1].split(", ")
        assert levels == [e.value for e in ClaudeEffort]
        args = workflow.split("claude_args: |\n")[1].splitlines()
        assert args[0].strip() == "--model ${{ inputs.model }}"
        assert args[1].strip() == "--effort ${{ inputs.effort }}"


async def test_every_run_has_its_own_model(client, github, db, jobs, site):
    request_id = await send(client, site, model="haiku")
    await jobs.pop()
    assert (await revise(client, request_id, model="opus")).status_code == 202
    await jobs.pop()
    await revise(client, request_id, "Now blue")  # not said: Sonnet
    await jobs.pop()
    used = ["haiku", "opus", "sonnet"]
    assert [d["model"] for d in github.dispatches] == used
    assert [r["model"] for r in (await look(client, request_id))["runs"]] == used
    assert list(await db.scalars(select(AgentRun.model).order_by(AgentRun.created_at))) == used


@pytest.mark.parametrize("model", ["claude-opus-5-6", "Opus", "", "sonnet --max-turns 999", None])
async def test_other_models_are_refused(client, github, db, jobs, site, model):
    assert (await ask(client, site, model=model)).status_code == 422
    assert await db.scalar(select(func.count()).select_from(Request)) == 0

    request_id = await draft(client, jobs, site)
    assert (await revise(client, request_id, model=model)).status_code == 422
    assert (await look(client, request_id))["status"] == "review"
    assert jobs == [] and len(github.dispatches) == 1


async def test_every_run_has_its_own_effort(client, github, jobs, site):
    request_id = await send(client, site, effort="low")
    await jobs.pop()
    await revise(client, request_id, effort="max")
    await jobs.pop()
    await revise(client, request_id, "Now blue")  # not said: medium
    await jobs.pop()
    used = ["low", "max", "medium"]
    assert [d["effort"] for d in github.dispatches] == used
    assert [r["effort"] for r in (await look(client, request_id))["runs"]] == used
    for effort in ("ultracode", "High", "", "low --max-turns 999", None):
        assert (await ask(client, site, effort=effort)).status_code == 422
        assert (await revise(client, request_id, effort=effort)).status_code == 422


async def test_run_from_before_models(client, github, db, jobs, site):
    """An old draft does not say which model made it; an old run still in the queue gets Sonnet."""
    request_id = await draft(client, jobs, site)
    await db.execute(update(AgentRun).values(model=None, effort=None))
    await db.commit()
    assert (await look(client, request_id))["runs"] == [{"model": None, "effort": None}]

    queued = await send(client, site, model="opus")
    await db.execute(update(AgentRun).values(model=None, effort=None))
    await db.commit()
    await jobs.pop()
    assert github.dispatches[-1]["model"] == "sonnet"
    assert (await look(client, queued))["runs"] == [{"model": "sonnet", "effort": "medium"}]


# --- Stop ---------------------------------------------------------------------------------


async def _stop_when(client, github, monkeypatch, request_id: str, job, status: str) -> None:
    async def pause():
        await asyncio.sleep(0)
        run = list(github.runs.values())[-1]
        if run["status"] == status:
            assert (await post(client, request_id, "stop")).status_code == 202

    with monkeypatch.context() as patch:
        patch.setattr("app.worker._pause", pause)
        await job


async def test_stop_cancels_the_run(client, github, db, jobs, site, monkeypatch):
    github.run_states = ["in_progress"] * 5 + ["success"]
    request_id = await send(client, site)
    await _stop_when(client, github, monkeypatch, request_id, jobs.pop(), "in_progress")
    assert set(github.cancels) == {(900, "cancel")}
    data = await look(client, request_id)
    assert data["status"] == "stopped"
    assert [e["text"] for e in data["events"]][-2:] == ["Stop requested", "Stopped"]
    assert (await post(client, request_id, "stop")).json()["status"] == "stopped"


async def test_stop_is_passed_on_at_once(client, github, jobs, site, monkeypatch):
    """Without waiting for the job, which may be between two polls or in another process."""
    github.run_states = ["in_progress"] * 9
    request_id = await send(client, site)
    job = jobs.pop()
    await _interrupt(github, monkeypatch, job, lambda: github.runs[900]["status"] == "in_progress")

    async def stopping() -> tuple[bool, bool]:
        [row] = (await client.get(f"/requests?site_id={site}")).json()
        return (await look(client, request_id))["stopping"], row["stopping"]

    assert await stopping() == (False, False)
    for _ in range(2):
        assert (await post(client, request_id, "stop")).json()["stopping"] is True
    assert github.cancels == [(900, "cancel")]
    assert await stopping() == (True, True)

    await app_jobs.pick_up()
    await jobs.pop()
    assert await stopping() == (False, False)
    assert (await look(client, request_id))["status"] == "stopped"


async def test_stop_while_the_branch_is_made_starts_none(client, github, jobs, site, monkeypatch):
    request_id = await send(client, site)
    create_branch = GitHubClient.create_branch

    async def stop_meanwhile(self, *args):
        await create_branch(self, *args)
        await post(client, request_id, "stop")

    monkeypatch.setattr(GitHubClient, "create_branch", stop_meanwhile)
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "stopped"
    assert github.dispatches == []


async def test_stop_just_after_the_run_ended(client, github, jobs, site, monkeypatch):
    request_id = await send(client, site)

    async def pause():
        run = github.runs[900]
        if run["status"] != "completed":
            run.update(status="completed", conclusion="success", states=[])
            await post(client, request_id, "stop")

    monkeypatch.setattr("app.worker._pause", pause)
    await jobs.pop()
    assert set(github.cancels) == {(900, "cancel")}  # GitHub answers 409, and that is fine
    assert (await look(client, request_id))["status"] == "stopped"


async def test_stop_before_the_run_starts_none(client, github, jobs, site):
    request_id = await send(client, site)
    await post(client, request_id, "stop")
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "stopped"
    assert github.dispatches == []


async def test_stop_while_the_preview_builds(client, github, jobs, site, monkeypatch):
    github.preview = "pending"
    request_id = await send(client, site)
    await _stop_when(client, github, monkeypatch, request_id, jobs.pop(), "completed")
    assert (await look(client, request_id))["status"] == "stopped"


async def test_stopped_revision_leaves_the_draft_alone(client, github, jobs, site, monkeypatch):
    """Claude saves a commit just before the cancellation: it must not be shipped unseen."""
    request_id = await draft(client, jobs, site)
    await revise(client, request_id)
    github.preview = "pending"
    await _stop_when(client, github, monkeypatch, request_id, jobs.pop(), "completed")
    assert (await look(client, request_id))["status"] == "review"
    assert github.branches[branch_of(request_id)] == "commit-900"
    github.preview = "success"
    await post(client, request_id, "approve")
    await jobs.pop()
    assert (await look(client, request_id))["status"] == "live"


async def test_not_ready_blocks_revisions_too(client, github, jobs, site):
    request_id = await draft(client, jobs, site)
    github.workflows["trunk"] = None
    response = await revise(client, request_id)
    assert response.json()["detail"]["code"] == "agent_not_ready"
    assert (await look(client, request_id))["status"] == "review"
    assert (await connect(client)).status_code == 201  # connecting again changes nothing here


# --- Removing the site meanwhile ----------------------------------------------------------


async def test_removing_the_site_cancels_the_run(
    client, github, db, jobs, site, monkeypatch, caplog
):
    github.run_states = ["in_progress"] * 9
    await send(client, site)

    async def pause():
        if await db.scalar(select(Site.id)):
            await db.commit()
            assert (await client.delete(f"/sites/{site}", headers=ORIGIN)).status_code == 204

    monkeypatch.setattr("app.worker._pause", pause)
    await jobs.pop()  # ends by itself
    assert github.cancels == [(900, "cancel")]
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


async def test_removing_the_site_while_the_run_starts(client, github, db, jobs, site, monkeypatch):
    dispatch = GitHubClient.dispatch_workflow

    async def removed_meanwhile(self, *args):
        started = await dispatch(self, *args)
        await client.delete(f"/sites/{site}", headers=ORIGIN)
        return started

    monkeypatch.setattr(GitHubClient, "dispatch_workflow", removed_meanwhile)
    await send(client, site)
    await jobs.pop()
    assert github.cancels == [(900, "cancel")]
    assert await db.scalar(select(func.count()).select_from(AgentRun)) == 0
