"""Minimal GitHub REST helpers (httpx) for branch / contents / trees."""
from __future__ import annotations

import base64
from typing import Any

import httpx

from app.config import get_settings


class GitHubError(RuntimeError):
    def __init__(self, text: str, status: int | None = None, reason: str | None = None) -> None:
        super().__init__(text)
        self.status = status
        self.reason = reason  # GitHub's own explanation, fit to show to a person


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


class GitHubClient:
    def __init__(self, token: str | None = None, repo: str | None = None) -> None:
        settings = get_settings()
        self.token = token or settings.github_token
        self.repo = repo or settings.github_repo  # owner/name
        if not self.token or not self.repo:
            raise GitHubError("GITHUB_TOKEN and GITHUB_REPO must be set")
        self.base = f"https://api.github.com/repos/{self.repo}"
        self._headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = path if path.startswith("http") else f"{self.base}{path}"
        async with httpx.AsyncClient(timeout=60.0) as client:
            r = await client.request(method, url, headers=self._headers, **kwargs)
            if r.status_code >= 400:
                raise GitHubError(
                    f"GitHub {method} {path} → {r.status_code}: {r.text[:500]}",
                    status=r.status_code,
                    reason=_reason(r),
                )
            if r.status_code == 204 or not r.content:
                return None
            return r.json()

    async def get_ref_sha(self, ref: str = "main") -> str:
        data = await self._request("GET", f"/git/ref/heads/{ref}")
        return data["object"]["sha"]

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

    async def list_file_paths(self, ref: str = "main") -> list[str]:
        sha = await self.get_ref_sha(ref)
        data = await self._request("GET", f"/git/trees/{sha}", params={"recursive": "1"})
        paths: list[str] = []
        for item in data.get("tree", []):
            if item.get("type") == "blob":
                paths.append(item["path"])
        return paths

    async def read_file(self, path: str, ref: str) -> tuple[str, str | None]:
        """Return (content, sha). sha is None for missing file (404)."""
        async with httpx.AsyncClient(timeout=60.0) as client:
            r = await client.get(
                f"{self.base}/contents/{path}",
                headers=self._headers,
                params={"ref": ref},
            )
            if r.status_code == 404:
                return "", None
            if r.status_code >= 400:
                raise GitHubError(f"GitHub GET contents/{path} → {r.status_code}: {r.text[:500]}")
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

    async def create_pull(self, title: str, body: str, head: str, base: str) -> dict[str, Any]:
        return await self._request(
            "POST", "/pulls", json={"title": title, "body": body, "head": head, "base": base}
        )

    async def get_pull(self, number: int) -> dict[str, Any]:
        return await self._request("GET", f"/pulls/{number}")

    async def squash_pull(self, number: int, title: str, head_sha: str) -> str:
        """Squash-merge the pull request at head_sha. Returns the merge commit's sha."""
        data = await self._request(
            "PUT",
            f"/pulls/{number}/merge",
            json={"merge_method": "squash", "commit_title": title, "sha": head_sha},
        )
        return data["sha"]

    async def compare(self, base: str, head: str) -> dict[str, Any]:
        return await self._request("GET", f"/compare/{base}...{head}")
