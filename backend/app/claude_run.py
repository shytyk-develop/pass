"""Runs of Claude, Codex and Gemini in GitHub Actions: starting one, and why one failed.

For changes to a site. An audit (app/geo/audit_job.py) is another kind of run of the same workflow.
"""
from __future__ import annotations

import base64
import binascii
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

import httpx

from app.agent_setup import WORKFLOW_FILE, WORKFLOW_PATH
from app.auth import AuthError
from app.github import GitHubClient, GitHubError
from app.models import AgentRun, Request
from app.providers import BY_ID, SUBSCRIPTION, agent_name

logger = logging.getLogger("pass.claude_run")

# timeout-minutes of the workflow's first job. GitHub reports a job that ran into it as cancelled.
TIME_LIMIT = timedelta(minutes=20)
TIME_LIMIT_SLACK = timedelta(seconds=15)

# GitHub takes at most 65,535 characters of inputs, and a text has up to 4,000.
EARLIER_CHANGES = 10


class RunFailed(Exception):
    """There is no draft, for a reason that a person can read."""

    def __init__(self, text: str, key_problem: str | None = None) -> None:
        super().__init__(text)
        self.key_problem = key_problem  # "missing" or "rejected"


def task_for(req: Request, runs: list[AgentRun]) -> str:
    """What the agent is told in the latest of the request's runs. app/reference.py adds to it."""
    *earlier, current = runs
    if not earlier:
        return current.text
    done = [
        run.text for run in earlier[1:] if run.commit_sha and not run.updates_draft
    ][-EARLIER_CHANGES:]
    if current.updates_draft:
        parts = [
            "A draft with a change to this site was made earlier. The site has changed since then in "
            "the same places, so the draft no longer fits. The files here are the site as it is now, "
            "without the draft. Make the draft's change again in them, and keep everything else that "
            "the site has now. The draft was made for this request:",
            req.text,
        ]
        if done:
            parts += ["These changes were made to it since then:", *done]
        return "\n\n".join(parts)
    parts = [
        "You are changing a draft that is already in this branch. It was made for this request:",
        req.text,
    ]
    if done:
        parts += ["These changes were made to it since then:", *done]
    parts += ["Now make this change to the draft and keep the rest:", current.text]
    return "\n\n".join(parts)


class NothingChanged(Exception):
    """The agent finished and left every file as it was. That is an answer, not a failure."""

    def __init__(self) -> None:
        super().__init__("Nothing changed")


class NotSeenYet(RunFailed):
    """GitHub refused to start the workflow as if it did not know the file, or its latest version.

    It takes a moment to notice a file that was just merged. Nothing was started.
    """


class Worker(Protocol):
    """Who does the work in a run, whatever it is for."""

    provider: str | None
    model: str | None


# “Unexpected inputs provided” and “Workflow does not have 'workflow_dispatch' trigger”.
STALE = re.compile(r"unexpected inputs|workflow_dispatch", re.I)


async def dispatch(
    gh: GitHubClient, base: str, run: AgentRun, branch: str, task: str, auth: str
) -> dict[str, Any] | None:
    """`auth`: which of the provider's keys to use. Only Claude has two."""
    inputs = {
        "task": task,
        "branch": branch,
        "provider": run.provider,
        "auth": auth,
        "model": run.model,
        "effort": run.effort or "",
    }
    return await start_workflow(gh, base, inputs)


async def start_workflow(gh: GitHubClient, base: str, inputs: dict[str, str]) -> dict[str, Any] | None:
    try:
        return await gh.dispatch_workflow(WORKFLOW_FILE, base, inputs)
    except GitHubError as exc:
        if exc.status == 404:
            raise NotSeenYet(
                f"GitHub doesn’t see the file {WORKFLOW_PATH} in the branch {base}. "
                "Try again in a few minutes"
            ) from exc
        if exc.status == 403 and not exc.is_rate_limit:
            raise RunFailed(
                "GitHub didn’t let Pass start the agent. Give the Pass app the Actions permission "
                "(read and write) and accept it in the app’s installation on GitHub"
                + (f" · {exc.reason}" if exc.reason else "")
            ) from exc
        if exc.status == 422:
            failure = NotSeenYet if STALE.search(exc.reason or "") else RunFailed
            raise failure(f"GitHub didn’t start the agent: {exc.reason or exc}") from exc
        raise


async def find_run(gh: GitHubClient, branch: str, known: set[int]) -> dict[str, Any] | None:
    """The run of this branch that Pass started without learning its id.

    The workflow puts the branch into the run's name.
    """
    for run in await gh.list_dispatched_runs(WORKFLOW_FILE):
        if run["display_title"] == f"Pass - {branch}" and run["id"] not in known:
            return run
    return None


# --- Why a run failed ---------------------------------------------------------------------

# How claude-code-action itself says that there is no key.
NO_TOKEN = re.compile(
    r"^\S+Z ##\[error\]Action failed with error: Environment variable validation failed", re.M
)
# The line that the workflow's steps print when they know why there is no draft: a word and, for some,
# what goes with it. The words are the providers' own, so that new ones can be learned here.
REASON = re.compile(r"^\S+Z pass-reason: ([a-z_]+)(?: (\S{1,8000}))?\r?$", re.M)
# The job that finds out why Codex stopped (app/templates/pass-agent.yml).
ASK_OPENAI_JOB = "Ask OpenAI what went wrong"


@dataclass(frozen=True)
class Reason:
    text: str
    key_problem: str | None = None


# What Claude Code and the workflow say → what it means.
MEANING = {
    "authentication_failed": "key_rejected",
    "oauth_org_not_allowed": "key_rejected",
    "billing_error": "no_money",
    "rate_limit": "limit",
    "model_not_found": "no_model",
    "overloaded": "temporary",
    "server_error": "temporary",
    "error_max_turns": "too_big",
}


def _openai(codes: set[str]) -> str:
    """The status and the code of OpenAI's answer to the tiny request."""
    if codes & {"401", "invalid_api_key"}:
        return "key_rejected"
    if any(c.endswith("_limit_exceeded") and c != "rate_limit_exceeded" for c in codes) or codes & {
        "402",
        "insufficient_quota",
        "credit_balance_exhausted",
    }:
        return "no_money"
    if codes & {"404", "model_not_found"}:
        return "no_model"
    if "429" in codes:
        return "limit"
    # 000: no answer at all.
    if any(re.fullmatch(r"5\d\d|000", c) for c in codes):
        return "temporary"
    return "unknown"  # it may have been fine again by then


def _gemini(words: set[str]) -> str:
    """What the workflow has found in the error of Gemini CLI. Google's statuses, most telling first."""
    if words & {"api_key_invalid", "unauthenticated", "401", "reported_as_leaked"}:
        return "key_rejected"
    if words & {"402", "prepay"}:
        return "no_money"
    if words & {"429", "resource_exhausted"}:
        return "no_model" if "limit_0" in words else "limit"  # 0: the key's plan has none of it
    if words & {"403", "permission_denied"}:
        return "no_money" if "billing" in words else "key_rejected"
    if words & {"404", "not_found"}:
        return "no_model"
    if words & {"500", "502", "503", "504", "unavailable", "internal", "deadline_exceeded"}:
        return "temporary"
    if "53" in words:  # Gemini CLI's own code for too many turns
        return "too_big"
    return "unknown"


def _file(encoded: str | None) -> str | None:
    """A file name from the log. An agent has chosen it, so only what can be read is shown."""
    try:
        name = base64.b64decode(encoded or "", validate=True).decode(errors="replace")
    except (binascii.Error, ValueError):
        return None
    name = "".join(c if c.isprintable() else "�" for c in name)
    return name if len(name) <= 120 else "…" + name[-119:]


ONLY_WITHOUT = "Send the request again and ask to leave that file alone, or change it on GitHub yourself"


def _refused(kind: str, agent: str, file: str | None) -> str | None:
    """The change was made, but it does not become a draft."""
    it = file or "a file that agents can’t change"
    if kind == "secret_found":
        where = f"{agent}’s change to {file}" if file else f"{agent}’s change"
        return (
            f"{where} contained a secret, so nothing was saved. Send the request again and ask to read "
            "keys from environment variables instead of writing them into files"
        )
    return {
        "workflow_file": f"{agent} changed {it}, so nothing was saved. Files in .github/workflows run "
        f"with access to the repository, and Pass doesn’t let agents change them. {ONLY_WITHOUT}",
        "agent_settings": f"{agent} changed {it}, so nothing was saved. It holds settings of AI "
        f"agents, and Pass doesn’t let agents change those. {ONLY_WITHOUT}",
        "git_file": f"{agent} changed {it}, so nothing was saved. Git’s own files can’t be part of a "
        "draft. Send the request again and ask to leave that file alone",
        "outside": f"{agent} tried to change {it} outside the project, so nothing was saved. Send the "
        "request again and ask to stay inside the project",
        "link": f"{agent} made {it} a link instead of a file, so nothing was saved. Send the request "
        "again and ask for a normal file",
        "too_large": f"{agent}’s change is larger than 5 MB, so nothing was saved. Split the task into "
        "parts, and add large files on GitHub yourself",
        "too_many_files": f"{agent} changed more than 500 files, so nothing was saved. Split the task "
        "into parts",
        "broken_patch": f"{agent}’s change could not be put into the draft, so nothing was saved. Send "
        "the request again",
    }.get(kind)


def explain(kind: str, run: Worker, auth: str, file: str | None = None) -> Reason:
    """A reason in words for the chat. Only a missing or a refused key is a problem with the key."""
    provider = BY_ID[run.provider or ""]
    name, agent = provider.name, provider.agent
    key = provider.key(auth) or provider.keys[0]
    it = "token" if key.auth == SUBSCRIPTION else "API key"
    if refused := _refused(kind, agent, file):
        return Reason(refused)
    if kind == "no_key":
        return Reason(
            f"There is no {name} {it} in the repository’s secrets. Save it there as {key.secret}: "
            "the Agent window shows how",
            "missing",
        )
    if kind == "key_rejected":
        return Reason(
            f"{name} didn’t accept the {it} from the repository’s secrets. It may have expired or "
            "been copied incompletely. Add a new one in the Agent window",
            "rejected",
        )
    model = provider.find(run.model or "")
    text = {
        "no_money": f"{name} refused because of billing. Your {it} is fine: check the plan, the "
        f"credit balance and the spending limits of your {name} account",
        "limit": f"{name}’s usage limit is used up. Your {it} is fine: wait until the limit resets "
        "and try again",
        "no_model": f"{model.name if model else 'This model'} isn’t available for your {it}. The {it} "
        "is fine: pick another model"
        + (", or turn on billing for the key’s project" if provider.id == "gemini" else ""),
        "temporary": f"{name} is temporarily unavailable. Try again in a few minutes",
        "too_big": "This task is too big for one run. Split it into parts and send them one by one",
    }.get(kind, f"Couldn’t find out why {agent} stopped. The run on GitHub has the details")
    return Reason(text)


def reason_in(log: str, run: AgentRun, auth: str) -> Reason:
    if run.provider == "claude" and NO_TOKEN.search(log):
        return explain("no_key", run, auth)
    # The last one: the task's own text is in the log too, before the agent starts.
    found = REASON.findall(log)
    word, more = found[-1] if found else ("unknown", "")
    if word in ("openai", "gemini"):
        said = {part for part in more.split(",") if part}
        return explain(_openai(said) if word == "openai" else _gemini(said), run, auth)
    return explain(MEANING.get(word, word), run, auth, _file(more) if more else None)


def duration(job: dict[str, Any]) -> timedelta:
    if not job.get("started_at") or not job.get("completed_at"):
        return timedelta(0)
    return datetime.fromisoformat(job["completed_at"]) - datetime.fromisoformat(job["started_at"])


def _telling(jobs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The job whose log has the reason."""
    asked = (
        j for j in jobs if j.get("name") == ASK_OPENAI_JOB and j["conclusion"] in ("success", "failure")
    )
    return next(asked, None) or next((j for j in jobs if j["conclusion"] == "failure"), None)


LOG_TRIES = 3


async def when_there(ask: Callable[[], Awaitable[Any]], pause: Callable[[], Awaitable[None]]) -> Any:
    """The jobs and the log of a run that has just ended may take a moment to show up. What they say is worth the wait:
    without it nobody knows that a key was refused."""
    for attempt in range(1, LOG_TRIES + 1):
        try:
            return await ask()
        except GitHubError as exc:
            if exc.status != 404 or attempt == LOG_TRIES:
                raise
        await pause()


async def why_failed(
    gh: GitHubClient, result: dict[str, Any], run: AgentRun, auth: str, pause: Callable[[], Awaitable[None]]
) -> RunFailed:
    """The reason of a finished run that did not succeed, as far as GitHub knows it."""
    conclusion = result["conclusion"]
    try:
        jobs = await when_there(lambda: gh.list_run_jobs(result["id"]), pause)
        if conclusion == "timed_out" or (
            conclusion == "cancelled"
            and any(duration(job) >= TIME_LIMIT - TIME_LIMIT_SLACK for job in jobs)
        ):
            return RunFailed(
                f"{agent_name(run.provider)} worked for more than 20 minutes and GitHub stopped the "
                "run. Split the task into parts"
            )
        if conclusion == "cancelled":
            return RunFailed("The run was cancelled on GitHub")
        job = _telling(jobs)
        reason = (
            reason_in(await when_there(lambda: gh.job_log(job["id"]), pause), run, auth) if job else explain("", run, auth)
        )
        return RunFailed(reason.text, reason.key_problem)
    except (GitHubError, AuthError, httpx.HTTPError) as exc:
        logger.warning("Run %s: can't read why it failed: %r", result["id"], exc)
        if conclusion == "cancelled":
            return RunFailed("The run was cancelled on GitHub")
        return RunFailed(explain("", run, auth).text)
