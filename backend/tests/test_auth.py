import asyncio
import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import func, select, update

from app import auth
from app.config import get_settings
from app.models import GitHubToken, Request, User, UserSession

pytestmark = pytest.mark.anyio

ORIGIN = {"Origin": "http://localhost:3000"}


def now() -> datetime:
    return datetime.now(timezone.utc)


async def start_login(client, github, code: str = "code-1") -> str:
    """Open /login and approve on the fake GitHub. Returns the state."""
    response = await client.get("/auth/github/login")
    query = {k: v[0] for k, v in parse_qs(urlparse(response.headers["location"]).query).items()}
    github.challenges[code] = query["code_challenge"]
    return query["state"]


async def callback(client, **params):
    return await client.get("/auth/github/callback", params=params)


async def log_in(client, github, code: str = "code-1"):
    state = await start_login(client, github, code)
    response = await callback(client, code=code, state=state)
    assert response.headers["location"] == "http://localhost:3000/workspace"
    return response


async def count(db, model) -> int:
    return await db.scalar(select(func.count()).select_from(model))


async def expire_access_token(db) -> None:
    await db.execute(update(GitHubToken).values(access_token_expires_at=now()))
    await db.commit()


# --- Login --------------------------------------------------------------------------------


async def test_login_sends_state_and_pkce_to_github(client):
    response = await client.get("/auth/github/login")
    assert response.status_code == 303
    url = urlparse(response.headers["location"])
    query = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert f"{url.scheme}://{url.netloc}{url.path}" == "https://github.com/login/oauth/authorize"
    assert query["client_id"] == "test-client-id"
    assert query["redirect_uri"] == "http://localhost:3000/api/auth/github/callback"
    assert query["code_challenge_method"] == "S256"
    assert len(query["code_challenge"]) == 43
    assert len(query["state"]) >= 32
    # The cookie is encrypted: neither the state nor the verifier can be read from it.
    assert query["state"] not in response.headers["set-cookie"]


async def test_login_without_settings_is_503(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "token_encryption_key", "not-a-key")
    assert (await client.get("/auth/github/login")).status_code == 503


async def test_callback_signs_in(client, github, db):
    response = await log_in(client, github)

    me = await client.get("/auth/me")
    assert me.status_code == 200
    user = await db.scalar(select(User))
    assert me.json() == {
        "id": str(user.id),
        "login": "octocat",
        "name": "Octo Cat",
        "avatar_url": "https://avatars.example/4242",
    }
    assert user.github_id == 4242

    cookie = next(c for c in response.headers.get_list("set-cookie") if "pass_session=" in c)
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Secure" not in cookie
    # Only the hash of the cookie's token is stored.
    stored = await db.scalar(select(UserSession))
    assert stored.token_hash == hashlib.sha256(client.cookies["pass_session"].encode()).hexdigest()
    assert "pass_login" not in client.cookies


async def test_cookies_are_secure_on_https(client, github, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_url", "https://site.example/")
    response = await client.get("/auth/github/login")
    assert "Secure" in response.headers["set-cookie"]
    # httpx keeps Secure cookies away from http, so carry the cookie over by hand.
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query["redirect_uri"] == ["https://site.example/api/auth/github/callback"]
    github.challenges["c"] = query["code_challenge"][0]
    pair = response.headers["set-cookie"].split(";")[0]
    done = await client.get(
        "/auth/github/callback",
        params={"code": "c", "state": query["state"][0]},
        headers={"Cookie": pair},
    )
    assert done.headers["location"] == "https://site.example/workspace"
    cookies = done.headers.get_list("set-cookie")
    assert len(cookies) == 2 and all("Secure" in c for c in cookies)


@pytest.mark.parametrize("state", ["wrong", "", "не-ascii", None])
async def test_callback_refuses_wrong_state(client, github, db, state):
    await start_login(client, github)
    params = {"code": "code-1"} if state is None else {"code": "code-1", "state": state}
    response = await callback(client, **params)
    assert response.headers["location"].endswith("/workspace?login_error=state")
    assert github.exchanges == []
    assert await count(db, UserSession) == 0


async def test_callback_refuses_another_browser(client, github, db):
    state = await start_login(client, github)
    client.cookies.clear()
    response = await callback(client, code="code-1", state=state)
    assert response.headers["location"].endswith("login_error=state")
    assert github.exchanges == []


async def test_callback_refuses_an_old_attempt(client, github, monkeypatch):
    state = await start_login(client, github)
    monkeypatch.setattr(auth, "LOGIN_TTL", timedelta(seconds=-1))
    response = await callback(client, code="code-1", state=state)
    assert response.headers["location"].endswith("login_error=state")


async def test_callback_works_once(client, github):
    state = await start_login(client, github)
    await callback(client, code="code-1", state=state)
    again = await callback(client, code="code-1", state=state)
    assert again.headers["location"].endswith("login_error=state")


async def test_callback_fails_when_pkce_does_not_match(client, github, db):
    state = await start_login(client, github)
    github.challenges["code-1"] = "challenge-of-someone-else"
    response = await callback(client, code="code-1", state=state)
    assert response.headers["location"].endswith("login_error=github")
    assert await count(db, User) == 0


async def test_callback_when_cancelled_or_github_is_down(client, github, db):
    state = await start_login(client, github)
    response = await callback(client, error="access_denied", state=state)
    assert response.headers["location"].endswith("login_error=denied")

    state = await start_login(client, github)
    github.down = True
    response = await callback(client, code="code-1", state=state)
    assert response.headers["location"].endswith("login_error=github")
    assert await count(db, UserSession) == 0


async def test_second_login_updates_the_user_and_replaces_the_session(client, github, db):
    await log_in(client, github)
    first = client.cookies["pass_session"]
    github.user |= {"login": "renamed", "name": None}
    await log_in(client, github, "code-2")

    assert (await client.get("/auth/me")).json()["login"] == "renamed"
    assert client.cookies["pass_session"] != first
    assert [await count(db, m) for m in (User, UserSession, GitHubToken)] == [1, 1, 1]


# --- Sessions and guards ------------------------------------------------------------------


async def test_me_needs_a_valid_session(client, github, db):
    assert (await client.get("/auth/me")).status_code == 401
    client.cookies.set("pass_session", "made-up")
    assert (await client.get("/auth/me")).status_code == 401
    client.cookies.clear()
    await log_in(client, github)
    await db.execute(update(UserSession).values(expires_at=now()))
    await db.commit()
    assert (await client.get("/auth/me")).status_code == 401


async def test_logout_ends_the_session_on_the_server(client, github, db):
    await log_in(client, github)
    token = client.cookies["pass_session"]
    assert (await client.post("/auth/logout")).status_code == 403
    assert (await client.get("/auth/me")).status_code == 200

    assert (await client.post("/auth/logout", headers=ORIGIN)).status_code == 204
    assert "pass_session" not in client.cookies
    client.cookies.set("pass_session", token)
    assert (await client.get("/auth/me")).status_code == 401
    assert (await client.post("/auth/logout", headers=ORIGIN)).status_code == 204


@pytest.mark.parametrize("allowed", ["octocat", "someone, OctoCat ,", "OCTOCAT"])
async def test_allowed_login_in_any_case(client, github, monkeypatch, allowed):
    monkeypatch.setattr(get_settings(), "allowed_github_logins", allowed)
    github.user["login"] = "Octocat"
    await log_in(client, github)
    assert (await client.get("/auth/me")).status_code == 200


@pytest.mark.parametrize("allowed", ["", " , ", "someone", "octocat2,octo"])
async def test_login_outside_the_list_is_refused(client, github, db, monkeypatch, allowed):
    monkeypatch.setattr(get_settings(), "allowed_github_logins", allowed)
    state = await start_login(client, github)
    response = await callback(client, code="code-1", state=state)
    assert response.headers["location"].endswith("/workspace?login_error=not_allowed")
    assert "pass_session" not in client.cookies
    assert [await count(db, m) for m in (User, UserSession, GitHubToken)] == [0, 0, 0]


@pytest.mark.parametrize("allowed", ["", "someone"])
async def test_removed_login_loses_access_at_once(client, github, db, monkeypatch, allowed):
    await log_in(client, github)
    monkeypatch.setattr(get_settings(), "allowed_github_logins", allowed)
    for method, path in [("GET", "/auth/me"), *_request_routes()]:
        response = await client.request(method, path, headers=ORIGIN, json={"text": "hi"})
        assert response.status_code == 401, (method, path)
    assert await count(db, Request) == 0
    assert (await client.post("/auth/logout", headers=ORIGIN)).status_code == 204


def test_nobody_is_allowed_by_default():
    from app.config import Settings

    assert Settings.model_fields["allowed_github_logins"].default == ""


def _request_routes() -> list[tuple[str, str]]:
    from app.main import app

    return [
        (method.upper(), path.replace("{request_id}", str(uuid.uuid4())))
        for path, methods in app.openapi()["paths"].items()
        if path.startswith("/requests")
        for method in methods
    ]


async def test_every_requests_route_needs_sign_in(client, db):
    routes = _request_routes()
    assert len(routes) == 4
    for method, path in routes:
        response = await client.request(method, path, headers=ORIGIN)
        assert response.status_code == 401, (method, path)
    assert await count(db, Request) == 0


async def test_requests_work_when_signed_in(client, github, db, monkeypatch):
    jobs = []

    def record(job):
        jobs.append(job)
        job.close()

    monkeypatch.setattr("app.routers.requests._start_job", record)
    await log_in(client, github)

    for headers in ({}, {"Origin": "https://evil.example"}, {"Origin": "null"}):
        response = await client.post("/requests", json={"text": "hi"}, headers=headers)
        assert response.status_code == 403
    assert jobs == [] and await count(db, Request) == 0

    for origin in ("http://localhost:3000", "https://site.example"):
        response = await client.post("/requests", json={"text": "hi"}, headers={"Origin": origin})
        assert response.status_code == 201
    assert len(jobs) == 2
    request_id = response.json()["id"]
    assert (await client.get(f"/requests/{request_id}")).json()["text"] == "hi"
    assert (await client.get(f"/requests/{request_id}/changes")).json() == []


# --- GitHub tokens ------------------------------------------------------------------------


async def test_tokens_are_encrypted_and_never_leave_the_server(client, github, db, caplog):
    caplog.set_level(logging.DEBUG)
    responses = [await log_in(client, github), await client.get("/auth/me")]
    user = await db.scalar(select(User))
    await expire_access_token(db)
    await auth.get_github_token(user.id)
    responses.append(await client.post("/auth/logout", headers=ORIGIN))

    row = await db.scalar(select(GitHubToken).execution_options(populate_existing=True))
    stored = row.access_token_encrypted + row.refresh_token_encrypted
    sent = "".join(r.text + str(r.headers.multi_items()) for r in responses)
    assert len(github.tokens) == 4
    for secret in [*github.tokens, "test-client-secret"]:
        assert secret not in stored
        assert secret not in sent
        assert secret not in caplog.text


async def test_fresh_token_is_not_refreshed(client, github, db):
    await log_in(client, github)
    user = await db.scalar(select(User))
    row = await db.scalar(select(GitHubToken))
    assert timedelta(hours=7, minutes=59) < row.access_token_expires_at - now() <= timedelta(hours=8)
    assert await auth.get_github_token(user.id) == "ghu_secret1"
    assert github.refreshes == []


async def test_parallel_requests_refresh_once(client, github, db):
    await log_in(client, github)
    user = await db.scalar(select(User))
    await expire_access_token(db)

    tokens = await asyncio.gather(*(auth.get_github_token(user.id) for _ in range(5)))

    assert tokens == ["ghu_secret2"] * 5
    assert github.refreshes == ["ghr_secret1"]
    # The new refresh token was saved too: the next refresh uses it.
    await expire_access_token(db)
    assert await auth.get_github_token(user.id) == "ghu_secret3"
    assert github.refreshes == ["ghr_secret1", "ghr_secret2"]


async def test_refused_refresh_token_means_sign_in_again(client, github, db):
    await log_in(client, github)
    user = await db.scalar(select(User))
    await expire_access_token(db)
    github.refresh_token = "revoked"
    for _ in range(2):
        with pytest.raises(auth.GitHubLoginRequired):
            await auth.get_github_token(user.id)
    assert len(github.refreshes) == 1
    await log_in(client, github, "code-2")
    assert await auth.get_github_token(user.id) == "ghu_secret2"


async def test_github_outage_keeps_the_refresh_token(client, github, db):
    await log_in(client, github)
    user = await db.scalar(select(User))
    await expire_access_token(db)
    github.down = True
    with pytest.raises(auth.GitHubUnavailable):
        await auth.get_github_token(user.id)
    github.down = False
    assert await auth.get_github_token(user.id) == "ghu_secret2"


async def test_expired_refresh_token_and_changed_key(client, github, db, monkeypatch):
    await log_in(client, github)
    user = await db.scalar(select(User))
    key = get_settings().token_encryption_key
    monkeypatch.setattr(
        get_settings(), "token_encryption_key", auth.Fernet.generate_key().decode()
    )
    with pytest.raises(auth.GitHubLoginRequired):
        await auth.get_github_token(user.id)
    monkeypatch.setattr(get_settings(), "token_encryption_key", key)
    await db.execute(
        update(GitHubToken).values(access_token_expires_at=now(), refresh_token_expires_at=now())
    )
    await db.commit()
    with pytest.raises(auth.GitHubLoginRequired):
        await auth.get_github_token(user.id)
    assert github.refreshes == []


async def test_app_without_token_expiry(client, github, db):
    github.expiring = False
    await log_in(client, github)
    user = await db.scalar(select(User))
    assert await auth.get_github_token(user.id) == "ghu_secret1"
