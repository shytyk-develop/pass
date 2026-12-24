"""Tests run against a throwaway Postgres and a fake GitHub. Nothing leaves this machine.

Postgres has to be installed (initdb and pg_ctl), but not running: a temporary server is started
on a free port and deleted afterwards. The database from .env is never used.
"""
import asyncio
import base64
import glob
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.fernet import Fernet

BACKEND = Path(__file__).resolve().parent.parent
APP_URL = "http://localhost:3000"


def _pg_binary(name: str) -> str:
    # Debian and Ubuntu (CI) keep the server binaries out of PATH.
    found = shutil.which(name) or next(
        iter(sorted(glob.glob(f"/usr/lib/postgresql/*/bin/{name}"), reverse=True)), None
    )
    if not found:
        pytest.exit(f"Tests need Postgres installed: {name} not found", returncode=1)
    return found


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_dir = Path(tempfile.mkdtemp(prefix="pass-test-pg-"))
_port = _free_port()


def database_url(name: str) -> str:
    return f"postgresql+asyncpg://pass@127.0.0.1:{_port}/{name}"


# The app reads its settings on import, and these win over .env.
os.environ.update(
    DATABASE_URL=database_url("pass_test"),
    XAI_API_KEY="",
    FRONTEND_ORIGIN="http://localhost:3000,https://site.example",
    GITHUB_APP_CLIENT_ID="test-client-id",
    GITHUB_APP_CLIENT_SECRET="test-client-secret",
    GITHUB_APP_SLUG="pass-test",
    ALLOWED_GITHUB_LOGINS="octocat,renamed",
    TOKEN_ENCRYPTION_KEY=Fernet.generate_key().decode(),
    APP_URL=APP_URL,
)


def alembic(*args: str, database: str = "pass_test") -> str:
    """Run the real command in a separate process, as in a deployment."""
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": database_url(database)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def create_database(name: str) -> None:
    subprocess.run(
        [_pg_binary("createdb"), "-h", "127.0.0.1", "-p", str(_port), "-U", "pass", name],
        check=True,
    )


@pytest.fixture(scope="session", autouse=True)
def postgres():
    data = str(_dir / "data")
    env = {**os.environ, "LC_ALL": "C"}
    try:
        subprocess.run(
            [_pg_binary("initdb"), "-D", data, "-U", "pass", "--auth=trust", "-E", "UTF8"],
            check=True,
            capture_output=True,
            env=env,
        )
        options = f"-p {_port} -c listen_addresses=127.0.0.1 -c unix_socket_directories="
        subprocess.run(
            [_pg_binary("pg_ctl"), "-D", data, "-w", "-l", str(_dir / "log"), "-o", options, "start"],
            check=True,
            stdout=subprocess.DEVNULL,
            env=env,
        )
        create_database("pass_test")
        alembic("upgrade", "head")
        yield
    finally:
        subprocess.run(
            [_pg_binary("pg_ctl"), "-D", data, "-m", "immediate", "stop"], capture_output=True
        )
        shutil.rmtree(_dir, ignore_errors=True)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    async def refuse(self, request):
        raise AssertionError(f"A test tried to reach {request.url.host}")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)


def repo(id: int, full_name: str, push: bool = True, branch: str = "main", **extra) -> dict:
    return {
        "id": id,
        "full_name": full_name,
        "private": False,
        "default_branch": branch,
        "homepage": "",
        "archived": False,
        "permissions": {"admin": False, "push": push, "pull": True},
        **extra,
    }


class FakeGitHub:
    """Answers the calls the app makes, and checks PKCE and tokens the way GitHub does."""

    def __init__(self) -> None:
        self.user = {
            "id": 4242,
            "login": "octocat",
            "name": "Octo Cat",
            "avatar_url": "https://avatars.example/4242",
        }
        self.challenges: dict[str, str] = {}  # code → code_challenge
        self.refresh_token = ""
        self.exchanges: list[dict[str, str]] = []
        self.refreshes: list[str] = []
        self.issued = 0
        self.down = False
        self.expiring = True
        self.token_login: dict[str, str] = {}  # working access tokens → whose they are
        # login → {installation id: its repositories}
        self.installations: dict[str, dict[int, list[dict]]] = {}
        self.suspended: set[int] = set()
        self.blocked: set[int] = set()  # installations that answer 403
        self.page_size = 100
        self.calls: list[tuple[str, str, str]] = []  # (login, method, path) on repositories
        self.merged = False
        # The agent's setup: branch → its workflow file (None: the branch has none)
        self.workflows: dict[str, str | None] = {"trunk": None}
        self.setup_pulls: dict[int, str] = {}  # number → open, closed or merged
        self.workflows_allowed = True

    @property
    def tokens(self) -> list[str]:
        return [f"{kind}_secret{n}" for n in range(1, self.issued + 1) for kind in ("ghu", "ghr")]

    def _issue(self, login: str) -> httpx.Response:
        self.issued += 1
        self.token_login[f"ghu_secret{self.issued}"] = login
        body = {"access_token": f"ghu_secret{self.issued}", "token_type": "bearer", "scope": ""}
        if self.expiring:
            self.refresh_token = f"ghr_secret{self.issued}"
            body |= {
                "expires_in": 28800,
                "refresh_token": self.refresh_token,
                "refresh_token_expires_in": 15897600,
            }
        return httpx.Response(200, json=body)

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("no route to github.com", request=request)
        if request.url.host == "api.github.com":
            return self._api(request)

        assert request.url == "https://github.com/login/oauth/access_token"
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        assert form["client_id"] == "test-client-id"
        assert form["client_secret"] == "test-client-secret"
        if form.get("grant_type") == "refresh_token":
            self.refreshes.append(form["refresh_token"])
            await asyncio.sleep(0.2)  # long enough for a second refresh to get in, if it could
            if form["refresh_token"] != self.refresh_token:
                return httpx.Response(200, json={"error": "bad_refresh_token"})
            # Renewing a token ends the old one.
            old = form["refresh_token"].replace("ghr_", "ghu_")
            return self._issue(self.token_login.pop(old, self.user["login"]))

        self.exchanges.append(form)
        digest = hashlib.sha256(form["code_verifier"].encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        if self.challenges.pop(form["code"], None) != challenge:
            return httpx.Response(200, json={"error": "bad_verification_code"})
        return self._issue(self.user["login"])

    def _page(self, request: httpx.Request, key: str, items: list) -> httpx.Response:
        page = int(request.url.params.get("page", 1))
        size = min(int(request.url.params["per_page"]), self.page_size)
        headers = {}
        if page * size < len(items):
            following = request.url.copy_set_param("page", page + 1)
            headers["Link"] = f'<{following}>; rel="next", <{following}>; rel="last"'
        body = {"total_count": len(items), key: items[(page - 1) * size : page * size]}
        return httpx.Response(200, json=body, headers=headers)

    def _api(self, request: httpx.Request) -> httpx.Response:
        login = self.token_login.get(request.headers["authorization"].removeprefix("Bearer "))
        if login is None:
            return httpx.Response(401, json={"message": "Bad credentials"})
        path = request.url.path
        mine = self.installations.get(login, {})
        if path == "/user":
            return httpx.Response(200, json=self.user)
        if path == "/user/installations":
            found = [
                {"id": i, "suspended_at": "2026-01-01T00:00:00Z" if i in self.suspended else None}
                for i in mine
            ]
            return self._page(request, "installations", found)
        if path.startswith("/user/installations/"):
            installation = int(path.split("/")[3])
            assert installation not in self.suspended
            if installation in self.blocked or installation not in mine:
                return httpx.Response(403, json={"message": "Resource not accessible"})
            return self._page(request, "repositories", mine[installation])
        return self._repo_api(login, request)

    def end_setup_pull(self, state: str) -> None:
        """Merge or close the open setup pull request on GitHub."""
        number = next(n for n, s in self.setup_pulls.items() if s == "open")
        self.setup_pulls[number] = state
        if state == "merged":
            self.workflows["trunk"] = self.workflows["pass/setup"]

    def _setup_api(self, request: httpx.Request, path: str, body: dict) -> httpx.Response | None:
        """The branch, the file and the pull request that set up the agent."""
        opened = [n for n, state in self.setup_pulls.items() if state == "open"]
        match request.method, path:
            case "POST", "git/refs" if body["ref"] == "refs/heads/pass/setup":
                assert body["sha"] == "trunk-sha"
                if "pass/setup" in self.workflows:
                    return httpx.Response(422, json={"message": "Reference already exists"})
                self.workflows["pass/setup"] = self.workflows["trunk"]
                return httpx.Response(201, json={})
            case "PATCH", "git/refs/heads/pass/setup":
                assert body == {"sha": "trunk-sha", "force": True}
                self.workflows["pass/setup"] = self.workflows["trunk"]
                for number in opened:  # GitHub closes a pull request that has nothing left in it
                    self.setup_pulls[number] = "closed"
                return httpx.Response(200, json={})
            case "GET", "contents/.github/workflows/pass-agent.yml":
                content = self.workflows[request.url.params["ref"]]
                if content is None:
                    return httpx.Response(404, json={"message": "Not Found"})
                encoded = base64.b64encode(content.encode()).decode()
                return httpx.Response(200, json={"content": encoded, "sha": "workflow-sha"})
            case "PUT", "contents/.github/workflows/pass-agent.yml":
                if not self.workflows_allowed:
                    message = "Resource not accessible by integration"
                    return httpx.Response(403, json={"message": message})
                assert body["branch"] == "pass/setup"
                exists = self.workflows["pass/setup"] is not None
                assert body.get("sha") == ("workflow-sha" if exists else None)
                self.workflows["pass/setup"] = base64.b64decode(body["content"]).decode()
                return httpx.Response(200, json={"commit": {"sha": "setup-sha"}})
            case "GET", "pulls" if request.url.params["head"].endswith(":pass/setup"):
                assert request.url.params["base"] == "trunk"
                assert request.url.params["state"] == "open"
                return httpx.Response(200, json=[{"number": n} for n in opened])
            case "POST", "pulls" if body["head"] == "pass/setup":
                assert body["base"] == "trunk"
                assert self.workflows["pass/setup"] != self.workflows["trunk"]
                if opened:
                    return httpx.Response(422, json={"message": "A pull request already exists"})
                number = 50 + len(self.setup_pulls)
                self.setup_pulls[number] = "open"
                return httpx.Response(201, json={"number": number})
        return None

    def _repo_api(self, login: str, request: httpx.Request) -> httpx.Response:
        """One repository whose default branch is `trunk`. Any other base branch is a 404."""
        method, path = request.method, request.url.path
        self.calls.append((login, method, path))
        _, _, owner, name, *rest = path.split("/")
        known = [r["full_name"] for repos in self.installations[login].values() for r in repos]
        if f"{owner}/{name}" not in known:
            return httpx.Response(404, json={"message": "Not Found"})
        body = json.loads(request.content) if request.content else {}
        if response := self._setup_api(request, "/".join(rest), body):
            return response
        pull = {
            "number": 7,
            "state": "open",
            "merged": self.merged,
            "mergeable": True,
            "merge_commit_sha": "merge-sha",
            "head": {"sha": "draft-sha"},
        }
        match method, "/".join(rest):
            case "GET", "git/ref/heads/trunk":
                return httpx.Response(200, json={"object": {"sha": "trunk-sha"}})
            case "POST", "git/refs":
                assert body["sha"] == "trunk-sha"
                return httpx.Response(201, json={})
            case "GET", "git/trees/trunk-sha":
                return httpx.Response(200, json={"tree": [{"type": "blob", "path": "app/page.tsx"}]})
            case "GET", "contents/app/page.tsx":
                content = base64.b64encode(b"old").decode()
                return httpx.Response(200, json={"content": content, "sha": "file-sha"})
            case "PUT", "contents/app/page.tsx":
                assert body["branch"].startswith("pass/req-")
                return httpx.Response(200, json={"commit": {"sha": "draft-sha"}})
            case "GET", "deployments":
                sha = request.url.params.get("sha", "draft-sha")
                kind = "Production" if sha == "merge-sha" else "Preview"
                return httpx.Response(200, json=[{"id": 1, "sha": sha, "environment": kind}])
            case "GET", "deployments/1/statuses":
                status = {"state": "success", "environment_url": f"https://{name}.example"}
                return httpx.Response(200, json=[status])
            case "GET", "pulls":
                assert request.url.params["base"] == "trunk"
                return httpx.Response(200, json=[])
            case "POST", "pulls":
                assert body["base"] == "trunk"
                return httpx.Response(201, json=pull)
            case "GET", "pulls/7":
                return httpx.Response(200, json=pull)
            case "PUT", "pulls/7/merge":
                self.merged = True
                return httpx.Response(200, json={"sha": "merge-sha"})
            case "GET", compare if compare.startswith("compare/trunk...pass/req-"):
                change = {"filename": "app/page.tsx", "additions": 1, "deletions": 0}
                return httpx.Response(200, json={"files": [change]})
        return httpx.Response(404, json={"message": "Not Found"})


@pytest.fixture
def github(monkeypatch) -> FakeGitHub:
    fake = FakeGitHub()
    for module in ("app.auth", "app.github"):
        monkeypatch.setattr(
            f"{module}._http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake))
        )
    return fake


@pytest.fixture
async def db(anyio_backend):
    """An empty database and a session to look into it."""
    from sqlalchemy import text

    from app.db import SessionLocal, engine

    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE users, sessions, github_tokens, sites, requests, events"))
    async with SessionLocal() as session:
        yield session
    await engine.dispose()  # pooled connections belong to this test's event loop


@pytest.fixture
async def client(db):
    from app.main import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        yield c


# --- Steps shared by the tests ------------------------------------------------------------


async def start_login(client, github, code: str = "code-1") -> str:
    """Open /login and approve on the fake GitHub. Returns the state."""
    response = await client.get("/auth/github/login")
    query = {k: v[0] for k, v in parse_qs(urlparse(response.headers["location"]).query).items()}
    github.challenges[code] = query["code_challenge"]
    return query["state"]


async def log_in(client, github, code: str = "code-1"):
    state = await start_login(client, github, code)
    params = {"code": code, "state": state}
    response = await client.get("/auth/github/callback", params=params)
    assert response.headers["location"] == f"{APP_URL}/workspace"
    return response


@pytest.fixture
def jobs(monkeypatch) -> list:
    """Background jobs, collected instead of started: await them in the test."""
    started: list = []
    monkeypatch.setattr("app.routers.requests._start_job", started.append)
    yield started
    for job in started:
        job.close()
