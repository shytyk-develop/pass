"""Agents in a site's own GitHub Actions: Pass adds one file, the workflow, and keeps it up to date.

The file goes in through a pull request that Pass merges itself. Pass overwrites only what it wrote:
a file that somebody has changed is replaced only when the person asks for that.

The workflow reads the providers' keys from the repository's secrets. Pass has no access to those and
never asks for them, so the person says for each provider that its secret is there. A run that finds
it missing or rejected takes that back (app/worker.py). One provider is enough to work.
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
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.github import GitHubClient, GitHubError, client_for
from app.models import Site, SiteKey
from app.providers import BY_ID, CLAUDE, PROVIDERS

logger = logging.getLogger("pass.agent_setup")

WORKFLOW_FILE = "pass-agent.yml"
WORKFLOW_PATH = f".github/workflows/{WORKFLOW_FILE}"
SETUP_BRANCH = "pass/setup"

WORKFLOW = (Path(__file__).parent / "templates" / "pass-agent.yml").read_bytes().decode()

# The older versions could only run Claude, and came in two kinds: this line told which secret they read.
_OAUTH_LINE = "claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"
_API_KEY_LINE = "anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}"

# fingerprint() of every version of the template, oldest first; the last one is the current one.
# After changing the template, add its fingerprint and keep the others: without them Pass takes its
# own older file for one that the user has changed, and stops updating it.
VERSIONS = (
    "e75673591cc74018113ecb20e73b1942db1a68f7d0e3a5065d2e020af5067a8c",
    "7915e802460afe5d860b3e4f9be9983b5c5a9c0cda3f9592d5dde1fe865437fc",
    "e5b72517de23211fc16e38655d4bbc89e1cb715852c9b1977ca653665de9bdd7",
    "908caa4d1c21aed455706dc53f51fed044226db33afac7a47b3469ce04f545f6",
    "4cd39f00cf4b1f05554fe562943fba0f8376f0d59f6ace334cd428163f1c7d0f",
    "83980c446439b9c39a31b2cb8189673c039cbf4f1f5f1d9a58deac295455bc2b",
    "2e7a1295824b6fc7a925b02fd7df2aa97a85761719856f3bb0d50f55c8e5c69c",
    "05da7308ae8c41627bb99f18fd9a0a7cd1cf90f24c566c5443ba5327f8f2e22f",
    "a98705c443bf1a35320ae714c8f2fbc599aa611eea1a2009fb2f29136e815729",
    "cc18b078cf81151b487c5f8a3a44e8f1e07d8081664c3105b5a32238a1532678",
    "3194865332cac36d64c8fe2ec85c684aec93e55c72ad83b75788ddaf847f94ae",
    "1b6dda0f65d21f795ee05b22bbc4272286a6ccecbc1bc0ebb0cb45c4c750b863",
    "572ed050da5ca68ededad095b3ac3fd91ce2b8c85804e9c8311efda355cd5836",
    "f4b35261c7d9ac53195fde813c5f388cd85c7bf87d82390b895983bca68da9c6",
)

PULL_TITLE = "Update the Pass agent workflow"
PULL_BODY = f"""Adds or updates `{WORKFLOW_PATH}`, which lets Pass run Claude, OpenAI Codex or Gemini in this repository's GitHub Actions.
Nothing else changes.

It starts only when Pass asks for a change, which it saves to a `pass/req-…` draft branch, or for a GEO audit, which only reads.

The keys belong in this repository's Actions secrets, and one of them is enough:
{", ".join(f"`{key.secret}`" for p in PROVIDERS for key in p.keys)}. Never paste them into Pass.
`OLOSTEP_API_KEY` is optional: with it a GEO audit also asks Google and AI assistants, through your own Olostep account."""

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
    """The same for both kinds of an older file, and for whitespace that does not matter."""
    text = _plain(content).replace(_API_KEY_LINE, _OAUTH_LINE)
    return hashlib.sha256(text.encode()).hexdigest()


Kind = Literal["missing", "current", "old", "changed"]


def identify(content: str | None) -> tuple[Kind, str | None]:
    """What the workflow file in a repository is, and which of Claude's keys it reads.

    None: it does not tell. The current file reads the one that it is told to.
    """
    if content is None:
        return "missing", None
    # A file that was changed by hand still tells which of the two the client uses.
    read = [k.auth for k in CLAUDE.keys if f"secrets.{k.secret}" in content]
    auth = read[0] if len(read) == 1 else None
    version = fingerprint(content)
    if version == VERSIONS[-1]:
        return "current", None
    return ("old" if version in VERSIONS else "changed"), auth


async def _look(gh: GitHubClient, ref: str) -> tuple[Kind, str | None]:
    content, sha = await gh.read_file(WORKFLOW_PATH, ref=ref)
    return identify(content if sha else None)


# --- The keys -----------------------------------------------------------------------------


async def _keys(session: AsyncSession, site: Site) -> dict[str, SiteKey]:
    rows = await session.scalars(
        select(SiteKey)
        .where(SiteKey.site_id == site.id)
        .execution_options(populate_existing=True)
    )
    return {row.provider: row for row in rows}


def _auth(provider: str, row: SiteKey | None, in_file: str | None = None) -> str:
    """Which of the provider's keys the site uses. Never a paid one that nobody has chosen."""
    chosen = (row.auth if row else None) or (in_file if provider == CLAUDE.id else None)
    return chosen or BY_ID[provider].keys[0].auth


async def key_of(session: AsyncSession, site: Site, provider: str) -> str:
    """The same for a run that is about to start: the file in the repository is the current one by now."""
    return _auth(provider, (await _keys(session, site)).get(provider))


async def _keep_auth(session: AsyncSession, site: Site, in_file: str | None) -> None:
    """Remember which key the older file read, before a new one takes its place.

    The repository can be connected by several people, and the file changes for all of them.
    """
    if in_file is None:
        return
    await session.execute(
        insert(SiteKey)
        .values(site_id=site.id, provider=CLAUDE.id, auth=in_file)
        .on_conflict_do_nothing()
    )
    await session.execute(
        update(SiteKey)
        .where(
            SiteKey.provider == CLAUDE.id,
            SiteKey.auth.is_(None),
            SiteKey.site_id.in_(
                select(Site.id).where(Site.github_repo_id == site.github_repo_id)
            ),
        )
        .values(auth=in_file)
        .execution_options(synchronize_session=False)
    )


async def forget_key(
    session: AsyncSession, site: Site, provider: str, problem: str, since: datetime
) -> None:
    """A run disproved “I've added it”, unless the user has said so again `since` it started."""
    await session.execute(
        update(SiteKey)
        .where(
            SiteKey.site_id == site.id,
            SiteKey.provider == provider,
            SiteKey.confirmed_at < since,
        )
        .values(confirmed_at=None, problem=problem)
        .execution_options(synchronize_session=False)
    )
    await session.commit()


# --- The file -----------------------------------------------------------------------------


async def agent_status(
    session: AsyncSession,
    gh: GitHubClient,
    site: Site,
    found: tuple[Kind, str | None] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """Where the setup stands, by what is on GitHub now, or by what the caller `found` there.

    An older file of ours is as good as the current one: Pass updates it before the next run.
    """
    kind, in_file = found or await _look(gh, site.default_branch)
    keys = await _keys(session, site)
    providers = []
    for provider in PROVIDERS:
        row = keys.get(provider.id)
        providers.append(
            {
                "id": provider.id,
                "auth": _auth(provider.id, row, in_file),
                "ready": bool(row and row.confirmed_at),
                "problem": row.problem if row else None,
            }
        )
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
        state = "ready" if any(p["ready"] for p in providers) else "needs_token"
    return {
        "state": state,
        "providers": providers,
        "public": not (await gh.get_repo())["private"],
        "pr_number": pull["number"] if pull else None,
        "pr_url": _pull_url(site, pull["number"]) if pull else None,
        "reason": reason if pull else None,
    }


async def can_run(session: AsyncSession, gh: GitHubClient, site: Site, provider: str) -> bool:
    """Whether a request may be started. A blocked update does not count: it is tried again then."""
    row = (await _keys(session, site)).get(provider)
    if row is None or row.confirmed_at is None:
        return False
    kind, _ = await _look(gh, site.default_branch)
    return kind in ("current", "old")


async def require_agent(session: AsyncSession, site: Site, provider: str) -> None:
    """Without the file or the provider's key there is nothing to start."""
    if not await can_run(session, client_for(site), site, provider):
        message = f"Set {BY_ID[provider].name} up for this site first"
        raise HTTPException(status_code=409, detail={"code": "agent_not_ready", "message": message})


def _pull_url(site: Site, number: int) -> str:
    return f"https://github.com/{site.repo}/pull/{number}"


async def _lock(session: AsyncSession, site: Site) -> None:
    """One change to the file at a time in a repository, whoever connected it. Until the commit."""
    await session.execute(select(func.pg_advisory_xact_lock(site.github_repo_id)))


async def _is_ours(gh: GitHubClient, base: str, head_sha: str) -> bool:
    """The commit changes the workflow file and nothing else, and makes it the current one."""
    files = (await gh.compare(base, head_sha)).get("files") or []
    if [f["filename"] for f in files] != [WORKFLOW_PATH]:
        return False
    return (await _look(gh, head_sha))[0] == "current"


async def _propose(gh: GitHubClient, site: Site) -> tuple[int, str]:
    """A pull request that puts the current file into the default branch: its number and commit."""
    base = site.default_branch
    pull = await gh.find_open_pull(head=SETUP_BRANCH, base=base)
    if pull and await _is_ours(gh, base, pull["head"]["sha"]):
        return pull["number"], pull["head"]["sha"]  # left from a time when it could not be merged

    # Starting over closes a pull request that is open with something else in it.
    await gh.reset_branch(SETUP_BRANCH, await gh.get_ref_sha(base))
    _, sha = await gh.read_file(WORKFLOW_PATH, ref=SETUP_BRANCH)
    try:
        written = await gh.write_file(
            path=WORKFLOW_PATH,
            content=WORKFLOW,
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
    pull = await gh.create_pull(title=PULL_TITLE, body=PULL_BODY, head=SETUP_BRANCH, base=base)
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
    kind, in_file = await _look(gh, site.default_branch)
    reason = None
    if kind in ("missing", "old") or (kind == "changed" and replace):
        await _keep_auth(session, site, in_file)
        try:
            number, head_sha = await _propose(gh, site)
        except SetupBlocked as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        site.agent_pr_number = number
        if kind == "missing":
            # Set up from scratch: ask about the keys again.
            await session.execute(
                update(SiteKey)
                .where(SiteKey.site_id == site.id)
                .values(confirmed_at=None, problem=None)
                .execution_options(synchronize_session=False)
            )
        reason = await _merge(gh, number, head_sha)
        if reason is None:
            kind = "current"
    status = await agent_status(session, gh, site, (kind, in_file), reason)
    await session.commit()
    return status


async def update_file(session: AsyncSession, site: Site) -> bool:
    """Before a run: replace an older file of ours with the current one. True if there was one.

    Raises SetupBlocked if no agent can run with what is in the repository.
    """
    await _lock(session, site)
    gh = client_for(site)
    kind, in_file = await _look(gh, site.default_branch)
    if kind == "old":
        await _keep_auth(session, site, in_file)
        number, head_sha = await _propose(gh, site)
        site.agent_pr_number = number
        reason = await _merge(gh, number, head_sha)
        await session.commit()
        if reason:
            raise SetupBlocked(
                "GitHub didn’t let Pass update its file in this repository, so nothing was "
                f"started: {reason.rstrip('.')}. Merge the pull request on GitHub, then try again · "
                + _pull_url(site, number)
            )
        return True
    await session.commit()
    if kind == "changed":
        raise SetupBlocked(
            f"The file {WORKFLOW_PATH} differs from Pass’s version, so nothing was started. "
            "Replace it with Pass’s version in the Agent window"
        )
    if kind == "missing":
        raise SetupBlocked(
            f"The file {WORKFLOW_PATH} is not in the branch {site.default_branch}. "
            "Set the agent up again in the Agent window"
        )
    return False


async def confirm_key(
    session: AsyncSession, site: Site, provider: str, auth: str | None
) -> dict[str, Any]:
    """The person says that the secret is saved on GitHub. Pass takes their word for it."""
    known = BY_ID.get(provider)
    if known is None or (auth is not None and known.key(auth) is None):
        raise HTTPException(status_code=422, detail="Pass doesn’t know this kind of key")
    status = await agent_status(session, client_for(site), site)
    if status["state"] not in ("needs_token", "ready"):
        raise HTTPException(status_code=409, detail="Add Pass’s file to this site first")
    now = next(p for p in status["providers"] if p["id"] == provider)
    said = {
        "auth": auth or now["auth"],
        "confirmed_at": datetime.now(timezone.utc),
        "problem": None,
    }
    await session.execute(
        insert(SiteKey)
        .values(site_id=site.id, provider=provider, **said)
        .on_conflict_do_update(index_elements=[SiteKey.site_id, SiteKey.provider], set_=said)
    )
    await session.commit()
    now |= {"auth": said["auth"], "ready": True, "problem": None}
    return status | {"state": "ready"}
