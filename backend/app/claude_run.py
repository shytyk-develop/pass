"""Claude's runs in GitHub Actions: starting one, and finding out why one failed."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx

from app.agent_setup import WORKFLOW_FILE, WORKFLOW_PATH
from app.auth import AuthError
from app.github import GitHubClient, GitHubError
from app.models import AgentRun, ClaudeEffort, ClaudeModel, Request

logger = logging.getLogger("pass.claude_run")

# timeout-minutes of the workflow. GitHub reports a job that ran into it as cancelled.
TIME_LIMIT = timedelta(minutes=20)
TIME_LIMIT_SLACK = timedelta(seconds=15)

# GitHub takes at most 65,535 characters of inputs, and a text has up to 4,000.
EARLIER_CHANGES = 10


class RunFailed(Exception):
    """There is no draft, for a reason that a person can read."""

    def __init__(self, text: str, token_problem: str | None = None) -> None:
        super().__init__(text)
        self.token_problem = token_problem  # "missing" or "rejected"


def task_for(req: Request, runs: list[AgentRun]) -> str:
    """What Claude is told in the latest of the request's runs. app/reference.py adds to it."""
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
    """Claude finished and left every file as it was. That is an answer, not a failure."""

    def __init__(self) -> None:
        super().__init__("Nothing changed")


class NotSeenYet(RunFailed):
    """GitHub refused to start the workflow as if it did not know the file, or its latest version.

    It takes a moment to notice a file that was just merged. Nothing was started.
    """


# “Unexpected inputs provided” and “Workflow does not have 'workflow_dispatch' trigger”.
STALE = re.compile(r"unexpected inputs|workflow_dispatch", re.I)


async def dispatch(
    gh: GitHubClient,
    base: str,
    branch: str,
    task: str,
    model: ClaudeModel,
    effort: ClaudeEffort,
) -> dict[str, Any] | None:
    inputs = {"task": task, "branch": branch, "model": model.value, "effort": effort.value}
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
                "GitHub didn’t let Pass start Claude. Give the Pass app the Actions permission "
                "(read and write) and accept it in the app’s installation on GitHub"
                + (f" · {exc.reason}" if exc.reason else "")
            ) from exc
        if exc.status == 422:
            failure = NotSeenYet if STALE.search(exc.reason or "") else RunFailed
            raise failure(f"GitHub didn’t start Claude: {exc.reason or exc}") from exc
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

NO_TOKEN = re.compile(
    r"^\S+Z ##\[error\]Action failed with error: Environment variable validation failed", re.M
)
# The line that the workflow's steps print when they know why there is no draft.
REASON = re.compile(r"^\S+Z pass-reason: ([a-z_]+)\r?$", re.M)

UNKNOWN = "Couldn’t find out why Claude stopped. The run on GitHub has the details"
TEMPORARY = "Claude is temporarily unavailable. Try again in a few minutes"


@dataclass(frozen=True)
class Reason:
    text: str
    token_problem: str | None = None


REASONS = {
    "authentication_failed": Reason(
        "Claude didn’t accept the token from the repository’s secrets. It may have expired or "
        "been copied incompletely. Add a new one in the Claude card",
        token_problem="rejected",
    ),
    "rate_limit": Reason(
        "Claude’s usage limit is used up. Your token is fine: wait until the limit resets and "
        "try again"
    ),
    "billing_error": Reason(
        "Claude refused because of billing. Your token is fine: check the plan or the credit "
        "balance of the Claude account"
    ),
    "error_max_turns": Reason(
        "This task is too big for one run. Split it into parts and send them one by one"
    ),
    # Not from Claude: the workflow's last step looks through the added lines before it saves them.
    "secret_found": Reason("Claude’s change contained a secret, so nothing was saved"),
    "overloaded": Reason(TEMPORARY),
    "server_error": Reason(TEMPORARY),
}
MISSING_TOKEN = Reason(
    "There is no Claude token in the repository’s secrets. Add it in the Claude card",
    token_problem="missing",
)


def reason_in(log: str) -> Reason:
    if NO_TOKEN.search(log):
        return MISSING_TOKEN
    # The last one: the task's own text is in the log too, before Claude starts.
    found = REASON.findall(log)
    return REASONS.get(found[-1] if found else "", Reason(UNKNOWN))


def _duration(job: dict[str, Any]) -> timedelta:
    if not job.get("started_at") or not job.get("completed_at"):
        return timedelta(0)
    return datetime.fromisoformat(job["completed_at"]) - datetime.fromisoformat(job["started_at"])


async def why_failed(gh: GitHubClient, run: dict[str, Any]) -> RunFailed:
    """The reason of a finished run that did not succeed, as far as GitHub knows it."""
    conclusion = run["conclusion"]
    try:
        jobs = await gh.list_run_jobs(run["id"])
        if conclusion == "timed_out" or (
            conclusion == "cancelled"
            and any(_duration(job) >= TIME_LIMIT - TIME_LIMIT_SLACK for job in jobs)
        ):
            return RunFailed(
                "Claude worked for more than 20 minutes and GitHub stopped the run. "
                "Split the task into parts"
            )
        if conclusion == "cancelled":
            return RunFailed("The run was cancelled on GitHub")
        failed = next((job for job in jobs if job["conclusion"] == "failure"), None)
        reason = reason_in(await gh.job_log(failed["id"])) if failed else Reason(UNKNOWN)
        return RunFailed(reason.text, reason.token_problem)
    except (GitHubError, AuthError, httpx.HTTPError) as exc:
        logger.warning("Run %s: can't read why it failed: %r", run["id"], exc)
        cancelled = conclusion == "cancelled"
        return RunFailed("The run was cancelled on GitHub" if cancelled else UNKNOWN)
