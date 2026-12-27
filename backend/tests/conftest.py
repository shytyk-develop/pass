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
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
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
        "node_id": f"R_{id}",
        "full_name": full_name,
        "private": False,
        "default_branch": branch,
        "homepage": "",
        "language": None,
        "pushed_at": "2026-01-01T10:00:00Z",
        "archived": False,
        "permissions": {"admin": False, "push": push, "pull": True},
        **extra,
    }


def git_sha(text: str) -> str:
    return hashlib.sha1(f"blob {len(text.encode())}\0{text}".encode()).hexdigest()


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
        self.files: dict[str, dict[str, str]] = {}  # repository → path → text
        self.queries: list[int] = []  # how many repositories each GraphQL query asked about
        self.graphql_answer = None  # instead of an answer: a Response, or an exception to raise
        self.page_size = 100
        self.calls: list[tuple[str, str, str]] = []  # (login, method, path) on repositories
        self.merged = False
        self.pull_branch = ""  # the branch of pull request 7
        # The agent's setup: branch → its workflow file (None: the branch has none)
        self.workflows: dict[str, str | None] = {"trunk": None}
        self.setup_pulls: dict[int, str] = {}  # number → open, closed or merged
        self.setup_sha = ""  # the commit of pass/setup
        self.setup_files = [".github/workflows/pass-agent.yml"]  # what that branch changes
        self.merge_answers: list = []  # used up first: a Response, or an exception to raise
        self.protected = ""  # why GitHub refuses to merge the setup, every time
        self.merges: list[dict] = []  # bodies of the calls that merged the setup
        self.repo_settings: dict[str, bool] = {}
        self.workflows_allowed = True
        # Claude's runs. A new one goes through run_states, one for each time it is asked about.
        self.branches: dict[str, str] = {}  # pass/req-… → its commit
        self.runs: dict[int, dict] = {}
        self.dispatches: list[dict] = []  # bodies of the calls that started a run
        self.dispatch_answers: list = []  # used up first: a Response, or an exception to raise
        self.answer_lost: BaseException | None = None  # raised once, after the run has started
        self.run_states = ["queued", "in_progress", "success"]
        self.claude_commits = True
        self.cancels: list[tuple[int, str]] = []
        self.job = {"started_at": "2026-01-01T10:00:00Z", "completed_at": "2026-01-01T10:03:00Z"}
        self.log = ""
        self.more_jobs: list[dict] = []  # besides the one that runs the agent, whose id is 5
        self.more_logs: dict[str, str] = {}  # id of such a job → its log
        self.log_status = 200
        self.steps: list[list[str]] = []  # used up one by one: the steps a running job has done
        self.preview = "success"
        self.preview_states: list[str] = []  # used up first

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
        if request.url.host == "logs.example":
            assert "authorization" not in request.headers  # the token is for GitHub only
            log = self.more_logs.get(request.url.path.strip("/"), self.log)
            return httpx.Response(self.log_status, text=log)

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
        if path == "/graphql":
            return self._graphql(mine, json.loads(request.content)["query"])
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

    def _graphql(self, mine: dict[int, list[dict]], query: str) -> httpx.Response:
        if isinstance(self.graphql_answer, Exception):
            raise self.graphql_answer
        if self.graphql_answer:
            return self.graphql_answer
        names = {r["node_id"]: r["full_name"] for repos in mine.values() for r in repos}
        data: dict = {}
        for part in re.split(r"(?=r\d+: node)", query)[1:]:
            alias, node_id = re.match(r'(r\d+): node\(id: "(.+?)"\)', part).groups()
            files = self.files.get(names.get(node_id, ""))
            asked = re.findall(r'(o\d+): object\(expression: "HEAD:(.*?)"\)', part)
            data[alias] = {o: self._object(files, path) for o, path in asked} if files else None
        self.queries.append(len(data))
        return httpx.Response(200, json={"data": data, "errors": [{"message": "some are closed"}]})

    def _object(self, files: dict[str, str], path: str) -> dict | None:
        if path in files:
            return {"text": files[path]}
        start = path + "/" if path else ""
        inside = {f[len(start) :].split("/")[0]: f for f in files if f.startswith(start)}
        entries = []
        for name, file in inside.items():
            is_file = start + name == file
            text = files[file] if is_file else ""
            entries.append(
                {
                    "name": name,
                    "type": "blob" if is_file else "tree",
                    "size": len(text),
                    "oid": git_sha(text),
                }
            )
        return {"entries": entries} if entries else None

    def end_setup_pull(self, state: str) -> None:
        """The user merges or closes the open setup pull request on GitHub."""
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
                self.setup_sha = "trunk-sha"
                return httpx.Response(201, json={})
            case "PATCH", "git/refs/heads/pass/setup":
                assert body == {"sha": "trunk-sha", "force": True}
                self.workflows["pass/setup"] = self.workflows["trunk"]
                self.setup_sha = "trunk-sha"
                self.setup_files = [".github/workflows/pass-agent.yml"]
                for number in opened:  # GitHub closes a pull request that has nothing left in it
                    self.setup_pulls[number] = "closed"
                return httpx.Response(200, json={})
            case "GET", "contents/.github/workflows/pass-agent.yml":
                ref = request.url.params["ref"]
                content = self.workflows["pass/setup" if ref == self.setup_sha else ref]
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
                self.setup_sha = f"setup-sha-{len(self.setup_pulls)}"
                return httpx.Response(200, json={"commit": {"sha": self.setup_sha}})
            case "GET", "pulls" if request.url.params["head"].endswith(":pass/setup"):
                assert request.url.params["base"] == "trunk"
                assert request.url.params["state"] == "open"
                head = {"sha": self.setup_sha}
                return httpx.Response(200, json=[{"number": n, "head": head} for n in opened])
            case "POST", "pulls" if body["head"] == "pass/setup":
                assert body["base"] == "trunk"
                assert self.workflows["pass/setup"] != self.workflows["trunk"]
                if opened:
                    return httpx.Response(422, json={"message": "A pull request already exists"})
                number = 50 + len(self.setup_pulls)
                self.setup_pulls[number] = "open"
                return httpx.Response(201, json={"number": number})
            case "GET", compare if compare == f"compare/trunk...{self.setup_sha}":
                one = {"additions": 1, "deletions": 0}
                changed = [{"filename": name, **one} for name in self.setup_files]
                return httpx.Response(200, json={"files": changed})
            case "GET", pull if (number := pull.removeprefix("pulls/")).isdigit() and int(
                number
            ) in self.setup_pulls:
                state = self.setup_pulls[int(number)]
                merged = state == "merged"
                pull = {"merged": merged, "state": "open" if state == "open" else "closed"}
                return httpx.Response(200, json=pull | {"mergeable": None})
            case "PUT", merge if merge.startswith("pulls/5"):
                number = int(merge.split("/")[1])
                answer = self.merge_answers.pop(0) if self.merge_answers else None
                if isinstance(answer, httpx.Response):
                    return answer
                if self.protected:
                    return httpx.Response(405, json={"message": self.protected})
                assert self.setup_pulls[number] == "open" and body["sha"] == self.setup_sha
                self.end_setup_pull("merged")
                self.merges.append(body)
                if answer:
                    raise answer
                return httpx.Response(200, json={"sha": "setup-merge-sha"})
        return None

    def start_run(self, branch: str) -> dict:
        number = 900 + len(self.runs)
        run = {
            "id": number,
            "display_title": f"Pass - {branch}",
            "html_url": f"https://github.com/o/r/actions/runs/{number}",
            "status": "queued",
            "conclusion": None,
            "states": list(self.run_states),
            "branch": branch,
        }
        self.runs[number] = run
        return run

    def _advance(self, run: dict) -> None:
        state = run["states"].pop(0) if run["states"] else run["conclusion"] or run["status"]
        if state in ("queued", "in_progress"):
            run["status"] = state
        elif run["status"] != "completed":
            run["status"], run["conclusion"] = "completed", state
            if state == "success" and self.claude_commits:
                self.branches[run["branch"]] = f"commit-{run['id']}"

    def _run_api(self, request: httpx.Request, path: str, body: dict) -> httpx.Response | None:
        """Draft branches and the runs of Claude's workflow."""
        parts = path.split("/")
        match request.method, parts:
            case "GET", ["git", "ref", "heads", "pass", name]:
                if f"pass/{name}" not in self.branches:
                    return httpx.Response(404, json={"message": "Not Found"})
                return httpx.Response(200, json={"object": {"sha": self.branches[f"pass/{name}"]}})
            case "POST", ["git", "refs"]:
                branch = body["ref"].removeprefix("refs/heads/")
                assert branch.startswith("pass/req-") and body["sha"]
                if branch in self.branches:
                    return httpx.Response(422, json={"message": "Reference already exists"})
                self.branches[branch] = body["sha"]
                return httpx.Response(201, json={})
            case "PATCH", ["git", "refs", "heads", "pass", name]:
                assert body["force"] is True
                self.branches[f"pass/{name}"] = body["sha"]
                return httpx.Response(200, json={})
            case "POST", ["actions", "workflows", "pass-agent.yml", "dispatches"]:
                if self.dispatch_answers:
                    answer = self.dispatch_answers.pop(0)
                    if isinstance(answer, Exception):
                        raise answer
                    return answer
                assert body["ref"] == "trunk" and body["return_run_details"] is True
                assert body["inputs"]["branch"] in self.branches
                self.dispatches.append(body["inputs"])
                run = self.start_run(body["inputs"]["branch"])
                if self.answer_lost:
                    lost, self.answer_lost = self.answer_lost, None
                    raise lost
                return httpx.Response(
                    200, json={"workflow_run_id": run["id"], "html_url": run["html_url"]}
                )
            case "GET", ["actions", "workflows", "pass-agent.yml", "runs"]:
                assert request.url.params["event"] == "workflow_dispatch"
                return httpx.Response(200, json={"workflow_runs": list(self.runs.values())[::-1]})
            case "GET", ["actions", "runs", number]:
                run = self.runs[int(number)]
                self._advance(run)
                return httpx.Response(200, json=run)
            case "POST", ["actions", "runs", number, ("cancel" | "force-cancel") as how]:
                run = self.runs[int(number)]
                self.cancels.append((run["id"], how))
                if run["status"] == "completed":
                    return httpx.Response(409, json={"message": "Cannot cancel a completed run"})
                run["states"] = ["cancelled"]
                return httpx.Response(202, json={})
            case "GET", ["actions", "runs", number, "jobs"]:
                run = self.runs[int(number)]
                done = self.steps.pop(0) if self.steps else []
                steps = [{"name": step, "conclusion": "success"} for step in done]
                job = {"id": 5, "conclusion": run["conclusion"], "steps": steps, **self.job}
                return httpx.Response(200, json={"jobs": [{"name": "agent", **job}, *self.more_jobs]})
            case "GET", ["actions", "jobs", number, "logs"]:
                where = f"https://logs.example/{number}?sig=x"
                return httpx.Response(302, headers={"Location": where})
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
        if not rest:
            repos = [r for found in self.installations[login].values() for r in found]
            found = next(r for r in repos if r["full_name"] == f"{owner}/{name}")
            return httpx.Response(200, json=found | self.repo_settings)
        if rest[:2] == ["git", "blobs"]:
            files = self.files.get(f"{owner}/{name}", {}).values()
            text = next((t for t in files if git_sha(t) == rest[2]), None)
            if text is None:
                return httpx.Response(404, json={"message": "Not Found"})
            content = base64.encodebytes(text.encode()).decode()  # in lines, like GitHub's
            return httpx.Response(200, json={"content": content, "encoding": "base64"})
        if response := self._setup_api(request, "/".join(rest), body):
            return response
        if response := self._run_api(request, "/".join(rest), body):
            return response
        if "/".join(rest) == "pulls":
            head = body["head"] if method == "POST" else request.url.params["head"].split(":")[1]
            self.pull_branch = head
        pull = {
            "number": 7,
            "state": "open",
            "merged": self.merged,
            "mergeable": True,
            "merge_commit_sha": "merge-sha",
            "head": {"sha": self.branches.get(self.pull_branch, "draft-sha")},
        }
        match method, "/".join(rest):
            case "GET", "git/ref/heads/trunk":
                return httpx.Response(200, json={"object": {"sha": "trunk-sha"}})
            case "GET", "deployments":
                draft = self.branches.get(request.url.params.get("ref"), "draft-sha")
                sha = request.url.params.get("sha", draft)
                kind = "Production" if sha == "merge-sha" else "Preview"
                creator = {"login": "vercel[bot]"}
                found = {"id": 1, "sha": sha, "environment": kind, "creator": creator}
                return httpx.Response(200, json=[found])
            case "GET", "deployments/1/statuses":
                state = self.preview_states.pop(0) if self.preview_states else self.preview
                status = {"state": state, "environment_url": f"https://{name}.example"}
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
            case "GET", compare if re.fullmatch(r"compare/[\w-]+\.\.\.trunk-sha", compare):
                return httpx.Response(200, json={"files": []})  # nobody else works on the site
            case "GET", "commits/merge-sha":
                change = {"filename": "app/page.tsx", "status": "modified", "patch": "+one line"}
                return httpx.Response(200, json={"files": [change]})
            case "GET", compare if compare.startswith("compare/trunk...pass/req-"):
                change = {"filename": "app/page.tsx", "additions": 1, "deletions": 0}
                return httpx.Response(200, json={"files": [change]})
        return httpx.Response(404, json={"message": "Not Found"})


@pytest.fixture
def github(monkeypatch) -> FakeGitHub:
    fake = FakeGitHub()
    for module in ("app.auth", "app.github"):
        monkeypatch.setattr(
            f"{module}._http",
            lambda: httpx.AsyncClient(
                transport=httpx.MockTransport(fake), follow_redirects=True
            ),
        )
    return fake


@pytest.fixture
async def db(anyio_backend):
    """An empty database and a session to look into it."""
    from sqlalchemy import text

    from app.db import SessionLocal, engine

    async with engine.begin() as conn:
        tables = "users, sessions, github_tokens, sites, site_keys, requests, events, agent_runs"
        geo = "geo_reports, geo_findings, geo_fixes"
        await conn.execute(text(f"TRUNCATE {tables}, {geo}"))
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
    monkeypatch.setattr("app.jobs._spawn", started.append)
    yield started
    for job in started:
        job.close()


@pytest.fixture
def pauses(monkeypatch) -> list[float]:
    """Nobody waits in the tests. Returns how long each wait would have been."""
    waited: list[float] = []
    real_sleep = asyncio.sleep

    async def sleep(seconds: float, *args) -> None:
        waited.append(seconds)
        await real_sleep(0)

    monkeypatch.setattr("app.worker.asyncio", SimpleNamespace(sleep=sleep, timeout=asyncio.timeout))
    monkeypatch.setattr("app.agent_setup.asyncio", SimpleNamespace(sleep=sleep))
    return waited


def set_up_claude(github: FakeGitHub) -> None:
    """The workflow file is in the default branch."""
    from app.agent_setup import WORKFLOW

    github.workflows["trunk"] = WORKFLOW


async def connect_with_claude(client, github, repo_id: int = 10, installation_id: int = 1) -> str:
    """Connect a repository whose default branch is `trunk` and make Claude ready."""
    set_up_claude(github)
    origin = {"Origin": "http://localhost:3000"}
    body = {"installation_id": installation_id, "repo_id": repo_id}
    site_id = (await client.post("/sites", json=body, headers=origin)).json()["id"]
    confirmed = await client.post(f"/sites/{site_id}/agent/confirm", headers=origin)
    assert confirmed.json()["state"] == "ready"
    return site_id
