"""Going back to an earlier version of a site, without any agent.

Pass adds a commit to the default branch that has exactly the files of that version. History is
never rewritten, so every version stays there to return to. Only `.github/workflows` is kept as it
is now: an older version would bring back an older file that runs the agents.

A restore is a request of its own. From the commit on it goes live like any draft: run_ship_job in
app/worker.py.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent_setup import SETUP_BRANCH
from app.github import GitHubClient, GitHubError, client_for
from app.models import UNFINISHED, Event, GeoReport, Request, RequestStatus, Site
from app.versions import find_commits, lock_site, merged_requests, not_built, number

logger = logging.getLogger("pass.restore")

BEFORE = "before Pass"
COMMIT_PAGES = 5  # of 100 commits: how far back Pass looks for what a restore undoes
COMMITS_SHOWN = 20
FILES_SHOWN = 20

GITHUB = ".github"
WORKFLOWS = "workflows"


class SiteMoved(Exception):
    """The default branch is not what the person saw when they confirmed."""

    def __init__(self) -> None:
        super().__init__("The site has changed since you confirmed, so nothing was restored")


class Mismatch(Exception):
    """What was merged is not the version that was asked for."""


def _refuse(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message})


# --- Files --------------------------------------------------------------------------------


def _entries(tree: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if tree.get("truncated"):
        text = "The repository has too many files in one folder"
        raise GitHubError(text, reason=text)
    return {
        e["path"]: {k: e[k] for k in ("path", "mode", "type", "sha")} for e in tree["tree"]
    }


async def _folder(gh: GitHubClient, entry: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if entry is None or entry["type"] != "tree":
        return {}
    return _entries(await gh.get_tree(entry["sha"]))


async def _wanted(
    gh: GitHubClient, version: str, now: str
) -> tuple[dict[str, dict], dict[str, dict], bool]:
    """The top folder and `.github` as they should be, and whether they are like that already.

    Whole folders are taken over by their sha, so no file is ever downloaded, whatever it is.
    """
    old = _entries(await gh.get_tree((await gh.get_commit(version))["tree"]["sha"]))
    new = _entries(await gh.get_tree((await gh.get_commit(now))["tree"]["sha"]))
    old_github, new_github = await _folder(gh, old.get(GITHUB)), await _folder(gh, new.get(GITHUB))
    folder = {name: e for name, e in old_github.items() if name != WORKFLOWS}
    if WORKFLOWS in new_github:
        folder[WORKFLOWS] = new_github[WORKFLOWS]

    def rest(top: dict[str, dict]) -> dict[str, dict]:
        return {name: e for name, e in top.items() if name != GITHUB or e["type"] != "tree"}

    top = rest(old)
    if folder:
        top.pop(GITHUB, None)  # a file of that name gives way to the folder
    return top, folder, top == rest(new) and folder == new_github


async def make_commit(gh: GitHubClient, message: str, version: str, base: str) -> str:
    """A commit on top of `base` with the files of `version`."""
    top, folder, _ = await _wanted(gh, version, base)
    if folder:
        sha = await gh.create_tree(list(folder.values()))
        top[GITHUB] = {"path": GITHUB, "mode": "040000", "type": "tree", "sha": sha}
    return await gh.create_commit(message, await gh.create_tree(list(top.values())), [base])


async def check_result(gh: GitHubClient, wanted: str, merged: str, name: str) -> None:
    """Raise Mismatch unless the merged commit has exactly the files that were wanted."""
    trees = [(await gh.get_commit(sha))["tree"]["sha"] for sha in (wanted, merged)]
    if trees[0] == trees[1]:
        return
    text = f"The site was changed at the same moment, so it is not exactly {name}"
    found = [await gh.get_tree(tree, recursive=True) for tree in trees]
    if any(tree.get("truncated") for tree in found):
        raise Mismatch(f"{text}. There are too many files to list the different ones")
    old, new = (
        {e["path"]: (e["mode"], e["sha"]) for e in tree["tree"] if e["type"] != "tree"}
        for tree in found
    )
    paths = sorted(path for path in old.keys() | new.keys() if old.get(path) != new.get(path))
    more = f" and {len(paths) - FILES_SHOWN} more" if len(paths) > FILES_SHOWN else ""
    raise Mismatch(f"{text}. Different files: {', '.join(paths[:FILES_SHOWN])}{more}")


# --- What a restore undoes ----------------------------------------------------------------


async def _main_line(gh: GitHubClient, head: str, until: str) -> tuple[list[dict], bool]:
    """The default branch from `head` back to `until`, without it, newest first.

    Side branches are left out: their merge stands for them. False: `until` was not found, because it
    is too far back or somebody has rewritten the history.
    """
    known: dict[str, dict] = {}
    line: list[dict] = []
    sha, page = head, 0
    while sha != until:
        while sha not in known:
            page += 1
            found = await gh.list_commits(head, page) if page <= COMMIT_PAGES else []
            if not found:
                return line, False
            known |= {c["sha"]: c for c in found}
        commit = known[sha]
        line.append(commit)
        if not commit["parents"]:
            return line, False
        sha = commit["parents"][0]["sha"]
    return line, True


async def _undone(
    gh: GitHubClient, site: Site, merged: list[Request], version: str, head: str
) -> tuple[list[dict], list[Request], bool]:
    """Commits that are not from Pass, and requests, that the site has now and the version has not."""
    line, complete = await _main_line(gh, head, version)
    if not complete:
        return [], [], False
    ours = {r.merge_sha: r for r in merged if r.merge_sha}
    pulls = await gh.list_pulls(head=SETUP_BRANCH, base=site.default_branch)
    setup = {p["merge_commit_sha"] for p in pulls if p.get("merged_at")}
    position = {c["sha"]: i for i, c in enumerate(line)}
    foreign, requests = [], []
    i: int | None = 0
    while i is not None and i < len(line):
        sha = line[i]["sha"]
        row = ours.get(sha)
        if row is not None:
            requests.append(row)
        if row is not None and row.restore_sha:
            # What came before is undone already: the site has what that older version had. Only a
            # commit that got in during the restore itself is still there.
            base = position.get(row.restore_base, len(line))
            foreign += [c for c in line[i + 1 : base] if c["sha"] not in setup | ours.keys()]
            i = position.get(row.restore_sha)
            continue
        if row is None and sha not in setup:
            foreign.append(line[i])
        i += 1
    return foreign, requests, True


def _commit(commit: dict[str, Any]) -> dict[str, Any]:
    details = commit["commit"]
    return {
        "sha": commit["sha"],
        "title": (details["message"].splitlines() or [""])[0][:200],
        "author": (details.get("author") or {}).get("name"),
        "url": commit["html_url"],
    }


# --- Asking and starting ------------------------------------------------------------------


async def _target(
    session: AsyncSession, gh: GitHubClient, site: Site, to: uuid.UUID | None
) -> tuple[str, str, int, list[Request]]:
    """The version to go back to: its name, commit and number, and all that is merged."""
    merged = await merged_requests(session, site.id)
    await find_commits(session, gh, merged)
    numbers = number(merged)
    if to is None:
        if not merged:
            raise HTTPException(status_code=404, detail="Version not found")
        sha = merged[0].merge_sha
        parents = (await gh.get_commit(sha))["parents"] if sha else []
        name, version, v = BEFORE, parents[0]["sha"] if parents else None, 0
    else:
        row = next((r for r in merged if r.id == to), None)
        if row is None or to not in numbers:
            raise HTTPException(status_code=404, detail="Version not found")
        name, version, v = f"v{numbers[to]}", row.merge_sha, numbers[to]
        if v == len(numbers) and not not_built(merged):
            raise _refuse("same", f"{name} is live already")
    if not version:
        raise _refuse("lost", f"GitHub no longer knows which commit {name} is, so it can’t be restored")
    return name, version, v, merged


async def refuse_while_busy(
    session: AsyncSession, site_id: uuid.UUID, but: uuid.UUID | None = None
) -> None:
    busy = select(Request.id).where(
        Request.site_id == site_id,
        Request.status.in_(UNFINISHED),
        Request.id != (but or uuid.UUID(int=0)),
    )
    if await session.scalar(busy.limit(1)):
        raise _refuse("busy", "Pass is still working on this site. Go back when that is done")
    # Before an audit starts its run it may merge a newer workflow file, and the site would not be as it was confirmed.
    starting = select(GeoReport.id).where(
        GeoReport.site_id == site_id, GeoReport.kind == "audit", GeoReport.status == "running", GeoReport.dispatched_at.is_(None)
    )
    if await session.scalar(starting.limit(1)):
        raise _refuse("busy", "An audit of this site is just starting. Go back in a few minutes")


async def _refuse_if_same(gh: GitHubClient, name: str, version: str, head: str) -> None:
    try:
        _, _, same = await _wanted(gh, version, head)
    except GitHubError as exc:
        if exc.status not in (404, 422):
            raise
        raise _refuse("lost", f"The commit of {name} is no longer in the repository") from exc
    if same:
        raise _refuse("same", f"The site has the same files as {name} already")


async def plan_restore(session: AsyncSession, site: Site, to: uuid.UUID | None) -> dict[str, Any]:
    """What the person is asked to confirm. Changes nothing."""
    await refuse_while_busy(session, site.id)
    gh = client_for(site)
    name, version, v, merged = await _target(session, gh, site, to)
    head = await gh.get_ref_sha(site.default_branch)
    await _refuse_if_same(gh, name, version, head)
    foreign, requests, complete = await _undone(gh, site, merged, version, head)
    numbers = number(merged)
    return {
        "name": name,
        "head": head,
        "undoes": [n for n in numbers.values() if n > v],
        "not_built": [r.text for r in requests if r.id not in numbers],
        "commits": [_commit(c) for c in foreign[:COMMITS_SHOWN]],
        "more_commits": max(0, len(foreign) - COMMITS_SHOWN),
        "complete": complete,
    }


async def start_restore(
    session: AsyncSession, site: Site, to: uuid.UUID | None, head: str
) -> tuple[uuid.UUID, bool]:
    """The restore's request, and whether it is new: a second click gets the one of the first."""
    gh = client_for(site)
    running = select(Request.id, Request.restore_sha, Request.restore_base).where(
        Request.site_id == site.id,
        Request.restore_sha.is_not(None),
        Request.status == RequestStatus.deploying,
    )

    async def already(version: str) -> uuid.UUID | None:
        row = (await session.execute(running)).first()
        same = row and (row.restore_sha, row.restore_base) == (version, head)
        return row.id if same else None

    name, version, _, _ = await _target(session, gh, site, to)
    if found := await already(version):
        return found, False
    if await gh.get_ref_sha(site.default_branch) != head:
        raise _refuse("moved", "The site has changed in the meantime")
    await _refuse_if_same(gh, name, version, head)

    await lock_site(session, site.id)
    if found := await already(version):
        return found, False
    await refuse_while_busy(session, site.id)
    req = Request(
        id=uuid.uuid4(),
        site_id=site.id,
        text=f"Back to {name}",
        status=RequestStatus.deploying,
        restore_sha=version,
        restore_base=head,
    )
    session.add(req)
    await session.flush()
    session.add(Event(request_id=req.id, source="pass", level="info", text=f"Going back to {name}"))
    await session.commit()
    return req.id, True
