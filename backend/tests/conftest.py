"""Tests run against a throwaway Postgres and a fake GitHub. Nothing leaves this machine.

Postgres has to be installed (initdb and pg_ctl), but not running: a temporary server is started
on a free port and deleted afterwards. The database from .env is never used.
"""
import glob
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs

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
    GITHUB_TOKEN="test-shared-token",
    GITHUB_REPO="test/test",
    XAI_API_KEY="",
    FRONTEND_ORIGIN="http://localhost:3000,https://site.example",
    GITHUB_APP_CLIENT_ID="test-client-id",
    GITHUB_APP_CLIENT_SECRET="test-client-secret",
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


class FakeGitHub:
    """Answers the calls app.auth makes, and checks PKCE the way GitHub does."""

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

    @property
    def tokens(self) -> list[str]:
        return [f"{kind}_secret{n}" for n in range(1, self.issued + 1) for kind in ("ghu", "ghr")]

    def _issue(self) -> httpx.Response:
        self.issued += 1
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
        import asyncio
        import base64
        import hashlib

        if self.down:
            raise httpx.ConnectError("no route to github.com", request=request)
        if request.url == "https://api.github.com/user":
            assert request.headers["authorization"] == f"Bearer ghu_secret{self.issued}"
            return httpx.Response(200, json=self.user)

        assert request.url == "https://github.com/login/oauth/access_token"
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        assert form["client_id"] == "test-client-id"
        assert form["client_secret"] == "test-client-secret"
        if form.get("grant_type") == "refresh_token":
            self.refreshes.append(form["refresh_token"])
            await asyncio.sleep(0.2)  # long enough for a second refresh to get in, if it could
            if form["refresh_token"] != self.refresh_token:
                return httpx.Response(200, json={"error": "bad_refresh_token"})
            return self._issue()

        self.exchanges.append(form)
        digest = hashlib.sha256(form["code_verifier"].encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        if self.challenges.pop(form["code"], None) != challenge:
            return httpx.Response(200, json={"error": "bad_verification_code"})
        return self._issue()


@pytest.fixture
def github(monkeypatch) -> FakeGitHub:
    fake = FakeGitHub()
    monkeypatch.setattr(
        "app.auth._http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake))
    )
    return fake


@pytest.fixture
async def db(anyio_backend):
    """An empty database and a session to look into it."""
    from sqlalchemy import text

    from app.db import SessionLocal, engine

    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE users, sessions, github_tokens, requests, events"))
    async with SessionLocal() as session:
        yield session
    await engine.dispose()  # pooled connections belong to this test's event loop


@pytest.fixture
async def client(db):
    from app.main import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        yield c
