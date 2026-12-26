"""Minimal GitHub REST helpers (httpx).

GitHubClient works with one repository; list_repos finds the repositories a person can connect.
"""
from __future__ import annotations

import base64
import json
import logging
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any
from urllib.parse import quote

import httpx

from app.auth import get_github_token
from app.models import Site

logger = logging.getLogger("pass.github")

API = "https://api.github.com"
LOG_BYTES = 1_000_000

TokenSource = Callable[[], Awaitable[str]]


def _http() -> httpx.AsyncClient:
    # A renamed or moved repository answers with a redirect.
    return httpx.AsyncClient(timeout=60.0, follow_redirects=True)


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


class GitHubError(RuntimeError):
    def __init__(self, text: str, status: int | None = None, reason: str | None = None) -> None:
        super().__init__(text)
        self.status = status
        self.reason = reason  # GitHub's own explanation, fit to show to a person

    @property
    def is_rate_limit(self) -> bool:
        """Too many calls: trying again later helps, unlike with a missing permission."""
        return self.status == 429 or "rate limit" in (self.reason or "").lower()


def _reason(response: httpx.Response) -> str | None:
    """GitHub's message plus the details it puts in `errors`."""
    try:
        data = response.json()
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    parts = [data.get("message")]
    errors = data.get("errors")
    for item in errors if isinstance(errors, list) else []:
        parts.append(item.get("message") if isinstance(item, dict) else str(item))
    return " · ".join(p for p in parts if p) or None


def _raise_for_error(r: httpx.Response, what: str) -> None:
    if r.status_code >= 400:
        raise GitHubError(
            f"GitHub {what} → {r.status_code}: {r.text[:500]}",
            status=r.status_code,
            reason=_reason(r),
        )


def _ref(name: str) -> str:
    """A branch name inside a URL path: it may contain `#` or `%`."""
    return quote(name, safe="/")


class GitHubClient:
    """One repository, on behalf of one user.

    `token` is called before every request. Renewing a token revokes the previous one, so a job
    that kept its first token would break as soon as another request renewed it.
    """

    def __init__(self, token: TokenSource, repo: str) -> None:
        self._token = token
        self.repo = repo  # owner/name
        self.base = f"{API}/repos/{repo}"

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = path if path.startswith("http") else f"{self.base}{path}"
        headers = _headers(await self._token())
        async with _http() as client:
            r = await client.request(method, url, headers=headers, **kwargs)
            _raise_for_error(r, f"{method} {path}")
            if r.status_code == 204 or not r.content:
                return None
            return r.json()

    async def get_ref_sha(self, ref: str) -> str:
        data = await self._request("GET", f"/git/ref/heads/{_ref(ref)}")
        return data["object"]["sha"]

    async def get_commit(self, sha: str) -> dict[str, Any]:
        """The bare commit: its tree and parents."""
        return await self._request("GET", f"/git/commits/{sha}")

    async def create_commit(self, message: str, tree: str, parents: list[str]) -> str:
        """A commit that no branch has yet. Returns its sha."""
        body = {"message": message, "tree": tree, "parents": parents}
        return (await self._request("POST", "/git/commits", json=body))["sha"]

    async def get_tree(self, sha: str, recursive: bool = False) -> dict[str, Any]:
        params = {"recursive": "1"} if recursive else None
        return await self._request("GET", f"/git/trees/{sha}", params=params)

    async def create_tree(self, entries: list[dict[str, Any]]) -> str:
        """A folder with exactly these entries. Returns its sha."""
        return (await self._request("POST", "/git/trees", json={"tree": entries}))["sha"]

    async def list_commits(self, sha: str, page: int) -> list[dict[str, Any]]:
        """100 commits that lead to this one, newest first."""
        params = {"sha": sha, "per_page": "100", "page": str(page)}
        return await self._request("GET", "/commits", params=params) or []

    async def get_changes(self, sha: str) -> list[dict[str, Any]]:
        """The files that a commit changed, with their diffs."""
        return (await self._request("GET", f"/commits/{sha}")).get("files") or []

    async def create_branch(self, branch: str, from_sha: str) -> None:
        try:
            await self._request(
                "POST",
                "/git/refs",
                json={"ref": f"refs/heads/{branch}", "sha": from_sha},
            )
        except GitHubError as e:
            # Branch already exists — reuse it
            if "422" not in str(e):
                raise

    async def reset_branch(self, branch: str, sha: str) -> None:
        """Make the branch point at sha, whatever it held before."""
        try:
            await self._request(
                "POST", "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": sha}
            )
        except GitHubError as exc:
            if exc.status != 422:  # 422: it exists already
                raise
            await self._request(
                "PATCH", f"/git/refs/heads/{_ref(branch)}", json={"sha": sha, "force": True}
            )

    async def get_repo(self) -> dict[str, Any]:
        return await self._request("GET", "")

    async def dispatch_workflow(
        self, file: str, ref: str, inputs: dict[str, str]
    ) -> dict[str, Any] | None:
        """Start a workflow. Returns workflow_run_id and html_url of exactly this run."""
        return await self._request(
            "POST",
            f"/actions/workflows/{file}/dispatches",
            json={"ref": ref, "inputs": inputs, "return_run_details": True},
        )

    async def list_dispatched_runs(self, file: str) -> list[dict[str, Any]]:
        """The workflow's latest runs that were started through the API or by hand."""
        params = {"event": "workflow_dispatch", "per_page": "50"}
        data = await self._request("GET", f"/actions/workflows/{file}/runs", params=params)
        return data["workflow_runs"]

    async def get_run(self, run_id: int) -> dict[str, Any]:
        return await self._request("GET", f"/actions/runs/{run_id}")

    async def cancel_run(self, run_id: int, force: bool = False) -> None:
        action = "force-cancel" if force else "cancel"
        await self._request("POST", f"/actions/runs/{run_id}/{action}")

    async def list_run_jobs(self, run_id: int) -> list[dict[str, Any]]:
        return (await self._request("GET", f"/actions/runs/{run_id}/jobs"))["jobs"]

    async def job_log(self, job_id: int) -> str:
        """The end of the job's log as text: a log has no limit, and why a job failed stands at its end.
        GitHub redirects to a storage that must not get our token: httpx drops the Authorization header when
        the host changes."""
        headers = _headers(await self._token()) | {"Accept-Encoding": "identity"}
        tail = bytearray()
        async with _http() as client:
            async with client.stream("GET", f"{self.base}/actions/jobs/{job_id}/logs", headers=headers) as r:
                if r.status_code >= 400:
                    await r.aread()
                    _raise_for_error(r, "GET job logs")
                async for piece in r.aiter_bytes():
                    tail += piece
                    if len(tail) > 2 * LOG_BYTES:
                        del tail[:-LOG_BYTES]
        return tail[-LOG_BYTES:].decode("utf-8", errors="replace")

    async def rerun(self, run_id: int, failed_only: bool) -> None:
        """Once more with the same inputs. `failed_only`: the jobs that failed, and those that need them."""
        await self._request("POST", f"/actions/runs/{run_id}/{'rerun-failed-jobs' if failed_only else 'rerun'}")

    async def rerun_job(self, job_id: int) -> None:
        """This job once more, and those that need it."""
        await self._request("POST", f"/actions/jobs/{job_id}/rerun")

    async def list_artifacts(self, run_id: int) -> list[dict[str, Any]]:
        """The files that a run has left, newest first."""
        found = (await self._request("GET", f"/actions/runs/{run_id}/artifacts", params={"per_page": "100"}))["artifacts"]
        return sorted(found, key=lambda a: a["created_at"], reverse=True)

    async def download_artifact(self, artifact_id: int, limit: int) -> bytes | None:
        """The archive, or None if it is larger than that. It is elsewhere, like a log: see job_log."""
        headers = _headers(await self._token()) | {"Accept-Encoding": "identity"}
        async with _http() as client:
            async with client.stream("GET", f"{self.base}/actions/artifacts/{artifact_id}/zip", headers=headers) as r:
                if r.status_code >= 400:
                    await r.aread()
                    _raise_for_error(r, "GET artifact")
                body = bytearray()
                async for piece in r.aiter_raw():
                    body += piece
                    if len(body) > limit:
                        return None
        return bytes(body)

    async def delete_artifact(self, artifact_id: int) -> None:
        await self._request("DELETE", f"/actions/artifacts/{artifact_id}")

    async def read_file(self, path: str, ref: str) -> tuple[str, str | None]:
        """Return (content, sha). sha is None for missing file (404)."""
        headers = _headers(await self._token())
        async with _http() as client:
            r = await client.get(
                f"{self.base}/contents/{path}", headers=headers, params={"ref": ref}
            )
            if r.status_code == 404:
                return "", None
            _raise_for_error(r, f"GET contents/{path}")
            data = r.json()
            if isinstance(data, list):
                raise GitHubError(f"{path} is a directory")
            raw = data.get("content") or ""
            encoding = data.get("encoding") or "base64"
            if encoding == "base64":
                content = base64.b64decode(raw).decode("utf-8", errors="replace")
            else:
                content = raw
            return content, data.get("sha")

    async def write_file(
        self,
        path: str,
        content: str,
        branch: str,
        message: str,
        sha: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            body["sha"] = sha
        return await self._request("PUT", f"/contents/{path}", json=body)

    async def list_deployments(self, **filters: str) -> list[dict[str, Any]]:
        """Deployments matching the filters (ref, sha, …), newest first."""
        return await self._request("GET", "/deployments", params=filters) or []

    async def list_deployment_statuses(self, deployment_id: int) -> list[dict[str, Any]]:
        """Statuses of one deployment, newest first."""
        return await self._request("GET", f"/deployments/{deployment_id}/statuses") or []

    async def find_open_pull(self, head: str, base: str) -> dict[str, Any] | None:
        owner = self.repo.split("/")[0]
        params = {"head": f"{owner}:{head}", "base": base, "state": "open"}
        pulls = await self._request("GET", "/pulls", params=params)
        return pulls[0] if pulls else None

    async def list_pulls(self, head: str, base: str) -> list[dict[str, Any]]:
        """The latest 100 pull requests of this branch, whatever became of them."""
        owner = self.repo.split("/")[0]
        params = {"head": f"{owner}:{head}", "base": base, "state": "all", "per_page": "100"}
        return await self._request("GET", "/pulls", params=params) or []

    async def close_pull(self, number: int) -> None:
        await self._request("PATCH", f"/pulls/{number}", json={"state": "closed"})

    async def create_pull(self, title: str, body: str, head: str, base: str) -> dict[str, Any]:
        return await self._request(
            "POST", "/pulls", json={"title": title, "body": body, "head": head, "base": base}
        )

    async def get_pull(self, number: int) -> dict[str, Any]:
        return await self._request("GET", f"/pulls/{number}")

    async def merge_pull(
        self, number: int, title: str, head_sha: str, method: str = "squash"
    ) -> str:
        """Merge the pull request at head_sha. Returns the merge commit's sha."""
        data = await self._request(
            "PUT",
            f"/pulls/{number}/merge",
            json={"merge_method": method, "commit_title": title, "sha": head_sha},
        )
        return data["sha"]

    async def compare(self, base: str, head: str) -> dict[str, Any]:
        return await self._request("GET", f"/compare/{_ref(base)}...{_ref(head)}")


def client_for(site: Site) -> GitHubClient:
    """The site's repository, with the token of the user who connected it."""
    return GitHubClient(partial(get_github_token, site.user_id), site.repo)


async def _all_pages(token: str, path: str, key: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    url: str | None = f"{API}{path}?per_page=100"
    async with _http() as client:
        while url:
            r = await client.get(url, headers=_headers(token))
            _raise_for_error(r, f"GET {path}")
            items += r.json()[key]
            url = r.links.get("next", {}).get("url")
    return items


async def list_installation_repos(token: str, installation_id: int) -> list[dict[str, Any]]:
    """Repositories that both the user and this installation of the app can reach."""
    path = f"/user/installations/{installation_id}/repositories"
    return [
        {
            "id": repo["id"],
            "node_id": repo["node_id"],
            "installation_id": installation_id,
            "full_name": repo["full_name"],
            "private": repo["private"],
            "default_branch": repo["default_branch"],
            "homepage": repo.get("homepage") or None,
            "language": repo.get("language"),
            "pushed_at": repo.get("pushed_at"),
            "can_write": bool((repo.get("permissions") or {}).get("push"))
            and not repo.get("archived")
            and not repo.get("disabled"),
        }
        for repo in await _all_pages(token, path, "repositories")
    ]


async def list_repos(token: str) -> list[dict[str, Any]]:
    """Every repository the user can reach through the app, by name."""
    repos: list[dict[str, Any]] = []
    for installation in await _all_pages(token, "/user/installations", "installations"):
        if installation.get("suspended_at"):
            continue
        try:
            repos += await list_installation_repos(token, installation["id"])
        except GitHubError as exc:
            # E.g. an organization that wants a fresh SSO sign-in must not hide the others.
            if exc.status not in (403, 404):
                raise
            logger.warning("Installation %s skipped: %s", installation["id"], exc)
    return sorted(repos, key=lambda repo: repo["full_name"].lower())


async def read_objects(
    token: str, wanted: dict[str, list[str]]
) -> dict[str, dict[str, dict[str, Any] | None]]:
    """Files and folders of several repositories in one query: node id → path → what is there.

    "" is the top folder. None: not there, or not for this user.
    """
    fields = "... on Blob { text } ... on Tree { entries { name oid size type } }"
    parts = []
    for r, (node_id, paths) in enumerate(wanted.items()):
        objects = " ".join(
            f"o{o}: object(expression: {json.dumps('HEAD:' + path.rstrip('/'))}) {{ {fields} }}"
            for o, path in enumerate(paths)
        )
        repo = f"node(id: {json.dumps(node_id)}) {{ ... on Repository {{ {objects} }} }}"
        parts.append(f"r{r}: {repo}")
    query = "query { " + " ".join(parts) + " }"
    async with _http() as client:
        r = await client.post(f"{API}/graphql", headers=_headers(token), json={"query": query})
    _raise_for_error(r, "POST graphql")
    answer = r.json()
    # One repository that is closed to us comes as an error next to the data of the others.
    if not (data := answer.get("data")):
        errors = answer.get("errors") or [{}]
        raise GitHubError(f"GitHub graphql: {errors[0].get('message')}", status=r.status_code)
    return {
        node_id: {path: (data.get(f"r{n}") or {}).get(f"o{o}") for o, path in enumerate(paths)}
        for n, (node_id, paths) in enumerate(wanted.items())
    }


async def read_blob(token: str, repo: str, sha: str) -> bytes:
    async with _http() as client:
        r = await client.get(f"{API}/repos/{repo}/git/blobs/{sha}", headers=_headers(token))
    _raise_for_error(r, "GET blob")
    return base64.b64decode(r.json()["content"])
