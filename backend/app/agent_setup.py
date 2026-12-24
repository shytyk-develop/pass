"""Claude in a site's own GitHub Actions: Pass adds one file, the workflow, and keeps it up to date.

The file goes in through a pull request that Pass merges itself. Pass overwrites only what it wrote:
a file that somebody has changed is replaced only when the person asks for that.

The workflow reads its credentials from the repository's secrets. Pass has no access to those and
never asks for them, so the person says that the secret is there. A run that finds it missing or
rejected takes that back (app/worker.py).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.github import GitHubClient, GitHubError, client_for
from app.models import Site

logger = logging.getLogger("pass.agent_setup")

WORKFLOW_FILE = "pass-agent.yml"
WORKFLOW_PATH = f".github/workflows/{WORKFLOW_FILE}"
SETUP_BRANCH = "pass/setup"

OAUTH_SECRET = "CLAUDE_CODE_OAUTH_TOKEN"
API_KEY_SECRET = "ANTHROPIC_API_KEY"

_OAUTH_LINE = "claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"
_API_KEY_LINE = "anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}"

_template = (Path(__file__).parent / "templates" / "pass-agent.yml").read_bytes().decode()
# Which secret the workflow reads → the file. Some clients run Claude with their own API key.
WORKFLOWS = {
    OAUTH_SECRET: _template,
    API_KEY_SECRET: _template.replace(_OAUTH_LINE, _API_KEY_LINE),
}

# fingerprint() of every version of the template, oldest first; the last one is the current one.
# After changing the template, add its fingerprint and keep the others: without them Pass takes its
# own older file for one that the user has changed, and stops updating it.
VERSIONS = (
    "e75673591cc74018113ecb20e73b1942db1a68f7d0e3a5065d2e020af5067a8c",
    "7915e802460afe5d860b3e4f9be9983b5c5a9c0cda3f9592d5dde1fe865437fc",
    "e5b72517de23211fc16e38655d4bbc89e1cb715852c9b1977ca653665de9bdd7",
    "908caa4d1c21aed455706dc53f51fed044226db33afac7a47b3469ce04f545f6",
    "4cd39f00cf4b1f05554fe562943fba0f8376f0d59f6ace334cd428163f1c7d0f",
)

PULL_TITLE = "Update the Pass agent workflow"
PULL_BODY = f"""Adds or updates `{WORKFLOW_PATH}`, which lets Pass run Claude in this repository's GitHub Actions.
Nothing else changes.

It starts only when Pass asks for a change and saves its work to a `pass/req-…` draft branch.

Claude's credentials belong in this repository's Actions secrets, as `%s`.
Never paste them into Pass."""

# Merging is tried for about 15 seconds: GitHub needs a moment to see that a new pull request can
# be merged, and quick checks may finish in that time.
MERGE_TRIES = 7
MERGE_PAUSE = 2.5  # seconds
# Ways to merge, the preferred one first → the repository's setting that allows it.
_MERGE_SETTING = {
    "squash": "allow_squash_merge",
    "merge": "allow_merge_commit",
    "rebase": "allow_rebase_merge",
}


class SetupBlocked(Exception):
    """Pass could not bring its file into the default branch, for a reason a person can read."""


def _plain(text: str) -> str:
    """The file without what editors and Git change on their own: line endings, trailing spaces."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip(" \t") for line in lines).rstrip("\n")


def fingerprint(content: str) -> str:
    """The same for both secrets, and for whitespace that does not matter."""
    text = _plain(content).replace(_API_KEY_LINE, _OAUTH_LINE)
    return hashlib.sha256(text.encode()).hexdigest()


Kind = Literal["missing", "current", "old", "changed"]


def identify(content: str | None) -> tuple[Kind, str]:
    """What the workflow file in a repository is, and which secret it reads."""
    if content is None:
        return "missing", OAUTH_SECRET
    # A file that was changed by hand still tells which of the two the client uses.
    secret = API_KEY_SECRET if f"secrets.{API_KEY_SECRET}" in content else OAUTH_SECRET
    version = fingerprint(content)
    if version == VERSIONS[-1]:
        return "current", secret
    return ("old" if version in VERSIONS else "changed"), secret


async def _look(gh: GitHubClient, ref: str) -> tuple[Kind, str]:
    content, sha = await gh.read_file(WORKFLOW_PATH, ref=ref)
    return identify(content if sha else None)


async def agent_status(
    gh: GitHubClient,
    site: Site,
    found: tuple[Kind, str] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """Where the setup stands, by what is on GitHub now, or by what the caller `found` there.

    An older file of ours is as good as the current one: Pass updates it before the next run.
    """
    kind, secret = found or await _look(gh, site.default_branch)
    pull = None
    if kind != "current":
        pull = await gh.find_open_pull(head=SETUP_BRANCH, base=site.default_branch)
    if kind == "changed":
        state = "changed"
    elif pull:
        state = "blocked"  # Pass merges its pull requests itself, so this one could not be
    elif kind == "missing":
        state = "not_connected"
    else:
        state = "ready" if site.agent_confirmed_at else "needs_token"
    return {
        "state": state,
        "secret_name": secret,
        "problem": site.agent_problem if state == "needs_token" else None,
        "public": not (await gh.get_repo())["private"],
        "pr_number": pull["number"] if pull else None,
        "pr_url": _pull_url(site, pull["number"]) if pull else None,
        "reason": reason if pull else None,
    }


async def can_run(gh: GitHubClient, site: Site) -> bool:
    """Whether a request may be started. A blocked update does not count: it is tried again then."""
    kind, _ = await _look(gh, site.default_branch)
    return kind in ("current", "old") and site.agent_confirmed_at is not None


def _pull_url(site: Site, number: int) -> str:
    return f"https://github.com/{site.repo}/pull/{number}"


async def _lock(session: AsyncSession, site: Site) -> None:
    """One change to the file at a time in a repository, whoever connected it. Until the commit."""
    await session.execute(select(func.pg_advisory_xact_lock(site.github_repo_id)))


async def _is_ours(gh: GitHubClient, base: str, head_sha: str, secret: str) -> bool:
    """The commit changes the workflow file and nothing else, and makes it the current one."""
    files = (await gh.compare(base, head_sha)).get("files") or []
    return [f["filename"] for f in files] == [WORKFLOW_PATH] and await _look(gh, head_sha) == (
        "current",
        secret,
    )


async def _propose(gh: GitHubClient, site: Site, secret: str) -> tuple[int, str]:
    """A pull request that puts the current file into the default branch: its number and commit."""
    base = site.default_branch
    pull = await gh.find_open_pull(head=SETUP_BRANCH, base=base)
    if pull and await _is_ours(gh, base, pull["head"]["sha"], secret):
        return pull["number"], pull["head"]["sha"]  # left from a time when it could not be merged

    # Starting over closes a pull request that is open with something else in it.
    await gh.reset_branch(SETUP_BRANCH, await gh.get_ref_sha(base))
    _, sha = await gh.read_file(WORKFLOW_PATH, ref=SETUP_BRANCH)
    try:
        written = await gh.write_file(
            path=WORKFLOW_PATH,
            content=WORKFLOWS[secret],
            branch=SETUP_BRANCH,
            message=PULL_TITLE,
            sha=sha,
        )
    except GitHubError as exc:
        # The branch was just written, so Contents is granted, and only this folder is refused.
        if exc.status not in (403, 404) or exc.is_rate_limit:
            raise
        logger.warning("Workflow file refused in %s: %s", site.repo, exc)
        raise SetupBlocked(
            "GitHub didn’t let Pass add the workflow file. Give the Pass app the Workflows "
            "permission (read and write), accept it in the app’s installation on GitHub, "
            "then try again"
        ) from exc
    pull = await gh.create_pull(
        title=PULL_TITLE, body=PULL_BODY % secret, head=SETUP_BRANCH, base=base
    )
    return pull["number"], written["commit"]["sha"]


async def _merge(gh: GitHubClient, number: int, head_sha: str) -> str | None:
    """Merge exactly this commit. Returns None when it is in, or why GitHub refused."""
    repo = await gh.get_repo()
    method = next((m for m, setting in _MERGE_SETTING.items() if repo.get(setting, True)), "squash")
    reason = ""
    for attempt in range(MERGE_TRIES):
        if attempt:
            await asyncio.sleep(MERGE_PAUSE)
        try:
            await gh.merge_pull(number, PULL_TITLE, head_sha, method)
            return None
        except (GitHubError, httpx.HTTPError) as exc:
            reason = getattr(exc, "reason", None) or "GitHub didn’t answer"
            logger.warning("Pull request %s in %s not merged: %s", number, gh.repo, reason)
        pull = await gh.get_pull(number)
        if pull["merged"]:
            return None  # only the answer got lost
        if pull["state"] != "open" or pull["mergeable"] is False:
            break
    return reason


async def enable_agent(session: AsyncSession, site: Site, replace: bool = False) -> dict[str, Any]:
    """Put the file into the default branch. One that the user has changed needs `replace`."""
    await _lock(session, site)
    gh = client_for(site)
    kind, secret = await _look(gh, site.default_branch)
    reason = None
    if kind in ("missing", "old") or (kind == "changed" and replace):
        try:
            number, head_sha = await _propose(gh, site, secret)
        except SetupBlocked as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        site.agent_pr_number = number
        if kind == "missing":
            site.agent_confirmed_at = None  # set up from scratch: ask about the token again
            site.agent_problem = None
        reason = await _merge(gh, number, head_sha)
        if reason is None:
            kind = "current"
    status = await agent_status(gh, site, (kind, secret), reason)
    await session.commit()
    return status


async def update_file(session: AsyncSession, site: Site) -> bool:
    """Before a run: replace an older file of ours with the current one. True if there was one.

    Raises SetupBlocked if Claude cannot run with what is in the repository.
    """
    await _lock(session, site)
    gh = client_for(site)
    kind, secret = await _look(gh, site.default_branch)
    if kind == "old":
        number, head_sha = await _propose(gh, site, secret)
        site.agent_pr_number = number
        reason = await _merge(gh, number, head_sha)
        await session.commit()
        if reason:
            raise SetupBlocked(
                "GitHub didn’t let Pass update its file in this repository, so Claude didn’t "
                f"start: {reason.rstrip('.')}. Merge the pull request on GitHub, then try again · "
                + _pull_url(site, number)
            )
        return True
    await session.commit()
    if kind == "changed":
        raise SetupBlocked(
            f"The file {WORKFLOW_PATH} differs from Pass’s version, so Claude didn’t start. "
            "Replace it with Pass’s version in the Claude card"
        )
    if kind == "missing":
        raise SetupBlocked(
            f"The file {WORKFLOW_PATH} is not in the branch {site.default_branch}. "
            "Set Claude up again in the Claude card"
        )
    return False


async def confirm_token(session: AsyncSession, site: Site) -> dict[str, Any]:
    """The person says that the secret is saved on GitHub. Pass takes their word for it."""
    status = await agent_status(client_for(site), site)
    if status["state"] == "needs_token":
        site.agent_confirmed_at = datetime.now(timezone.utc)
        site.agent_problem = None
        await session.commit()
        status |= {"state": "ready", "problem": None}
    elif status["state"] != "ready":
        raise HTTPException(status_code=409, detail="Enable Claude for this site first")
    return status
