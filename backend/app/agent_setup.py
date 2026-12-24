"""Claude in a site's own GitHub Actions: Pass adds the workflow file through a pull request.

The workflow reads its credentials from the repository's secrets. Pass has no access to those and
never asks for them, so the person says that the secret is there. A run that finds it missing or
rejected takes that back (app/worker.py).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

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

_template = (Path(__file__).parent / "templates" / "pass-agent.yml").read_bytes().decode()
# Which secret the workflow reads → the file. Some clients run Claude with their own API key.
WORKFLOWS = {
    OAUTH_SECRET: _template,
    API_KEY_SECRET: _template.replace(
        "claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}",
        "anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}",
    ),
}

PULL_TITLE = "Add the Pass agent workflow"
PULL_BODY = f"""Adds `{WORKFLOW_PATH}`, which lets Pass run Claude in this repository's GitHub Actions.

It starts only when Pass asks for a change and saves its work to a `pass/req-…` draft branch.

After merging, save the secret `%s` in this repository's Actions secrets. Never paste it into Pass."""


def _plain(text: str) -> str:
    """The file without what editors and Git change on their own: line endings, trailing spaces."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip(" \t") for line in lines).rstrip("\n")


def secret_of(content: str) -> str | None:
    """The secret that a correct workflow file reads; None if the file is not ours as it should be."""
    plain = _plain(content)
    return next((name for name, file in WORKFLOWS.items() if _plain(file) == plain), None)


async def _status(
    gh: GitHubClient,
    site: Site,
    state: str,
    secret: str,
    pr: int | None,
    outdated: bool = False,
) -> dict[str, Any]:
    return {
        "state": state,
        "outdated": outdated,
        "secret_name": secret,
        "problem": site.agent_problem if state == "needs_token" else None,
        "public": not (await gh.get_repo())["private"],
        "pr_number": pr,
        "pr_url": f"https://github.com/{site.repo}/pull/{pr}" if pr else None,
    }


async def agent_status(gh: GitHubClient, site: Site) -> dict[str, Any]:
    """Where the setup stands, by what is on GitHub now."""
    content, sha = await gh.read_file(WORKFLOW_PATH, ref=site.default_branch)
    secret = secret_of(content) if sha else None
    if secret:
        state = "ready" if site.agent_confirmed_at else "needs_token"
        return await _status(gh, site, state, secret, site.agent_pr_number)

    # A file that was changed by hand still tells which of the two the client uses.
    wanted = API_KEY_SECRET if f"secrets.{API_KEY_SECRET}" in content else OAUTH_SECRET
    pull = await gh.find_open_pull(head=SETUP_BRANCH, base=site.default_branch)
    if pull is not None:
        return await _status(gh, site, "waiting_merge", wanted, pull["number"])
    return await _status(gh, site, "not_connected", wanted, None, outdated=sha is not None)


async def enable_agent(session: AsyncSession, site: Site) -> dict[str, Any]:
    """Open the pull request with the workflow file, unless it is open or merged already."""
    # One at a time for a repository, whoever connected it: moving the branch closes an open PR.
    await session.execute(select(func.pg_advisory_xact_lock(site.github_repo_id)))
    gh = client_for(site)
    status = await agent_status(gh, site)
    if status["state"] != "not_connected":
        return status

    base, secret = site.default_branch, status["secret_name"]
    await gh.reset_branch(SETUP_BRANCH, await gh.get_ref_sha(base))
    _, sha = await gh.read_file(WORKFLOW_PATH, ref=SETUP_BRANCH)
    try:
        await gh.write_file(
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
        raise HTTPException(
            status_code=403,
            detail=(
                "GitHub didn’t let Pass add the workflow file. Give the Pass app the Workflows "
                "permission (read and write), accept it in the app’s installation on GitHub, "
                "then try again"
            ),
        ) from exc
    pull = await gh.create_pull(
        title=PULL_TITLE, body=PULL_BODY % secret, head=SETUP_BRANCH, base=base
    )

    site.agent_pr_number = pull["number"]
    if not status["outdated"]:
        site.agent_confirmed_at = None  # set up from scratch: ask about the token again
        site.agent_problem = None
    await session.commit()
    return await _status(gh, site, "waiting_merge", secret, pull["number"])


async def confirm_token(session: AsyncSession, site: Site) -> dict[str, Any]:
    """The person says that the secret is saved on GitHub. Pass takes their word for it."""
    status = await agent_status(client_for(site), site)
    if status["state"] == "needs_token":
        site.agent_confirmed_at = datetime.now(timezone.utc)
        site.agent_problem = None
        await session.commit()
        status |= {"state": "ready", "problem": None}
    elif status["state"] != "ready":
        raise HTTPException(status_code=409, detail="Merge the setup pull request first")
    return status
