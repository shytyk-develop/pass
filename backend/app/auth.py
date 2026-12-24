"""Sign-in with the GitHub App: OAuth with state and PKCE, sessions, encrypted GitHub tokens.

GitHub tokens stay on the server. They are encrypted before they reach the database, and errors
raised here carry only GitHub's error code, never a response body.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import SessionLocal, get_session
from app.models import GitHubToken, User, UserSession

logger = logging.getLogger("pass.auth")

AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
USER_URL = "https://api.github.com/user"

SESSION_COOKIE = "pass_session"
SESSION_TTL = timedelta(days=30)
LOGIN_COOKIE = "pass_login"
LOGIN_TTL = timedelta(minutes=10)

# Refresh a little early, so that a token does not expire halfway through a job.
REFRESH_MARGIN = timedelta(minutes=5)


class AuthError(Exception):
    """Sign-in or a token refresh failed. The message is safe to log."""


class GitHubUnavailable(AuthError):
    """GitHub did not give a usable answer; trying again later may work."""


class GitHubRejected(AuthError):
    """GitHub refused the request. `code` is its error code, e.g. `bad_refresh_token`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class GitHubLoginRequired(AuthError):
    """No working GitHub token is left for this user: they have to sign in again."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- Encryption ---------------------------------------------------------------------------


def _fernet() -> Fernet:
    return Fernet(get_settings().token_encryption_key)


def _encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def _decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def is_configured() -> bool:
    settings = get_settings()
    if not settings.github_app_client_id or not settings.github_app_client_secret:
        return False
    try:
        _fernet()
    except ValueError:
        return False
    return True


# --- state and PKCE -----------------------------------------------------------------------


@dataclass
class LoginAttempt:
    """What the browser has to bring back to the callback, kept in an encrypted cookie."""

    state: str
    verifier: str = field(repr=False)

    @classmethod
    def new(cls) -> LoginAttempt:
        return cls(state=secrets.token_urlsafe(32), verifier=secrets.token_urlsafe(64))

    def to_cookie(self) -> str:
        return _encrypt(json.dumps({"state": self.state, "verifier": self.verifier}))

    @classmethod
    def from_cookie(cls, cookie: str | None) -> LoginAttempt | None:
        """None if the cookie is missing, altered or older than LOGIN_TTL."""
        if not cookie:
            return None
        try:
            raw = _fernet().decrypt(cookie.encode(), ttl=int(LOGIN_TTL.total_seconds()))
            data = json.loads(raw)
            return cls(state=data["state"], verifier=data["verifier"])
        except (InvalidToken, ValueError, KeyError, TypeError):
            return None

    def matches(self, state: str | None) -> bool:
        return bool(state) and secrets.compare_digest(self.state.encode(), state.encode())

    def authorize_url(self) -> str:
        digest = hashlib.sha256(self.verifier.encode()).digest()
        settings = get_settings()
        query = {
            "client_id": settings.github_app_client_id,
            "redirect_uri": settings.github_callback_url,
            "state": self.state,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"


# --- GitHub -------------------------------------------------------------------------------


@dataclass
class TokenSet:
    access_token: str = field(repr=False)
    access_expires_at: datetime | None
    refresh_token: str | None = field(repr=False)
    refresh_expires_at: datetime | None

    def columns(self) -> dict:
        """Values for the github_tokens table."""
        return {
            "access_token_encrypted": _encrypt(self.access_token),
            "access_token_expires_at": self.access_expires_at,
            "refresh_token_encrypted": _encrypt(self.refresh_token) if self.refresh_token else None,
            "refresh_token_expires_at": self.refresh_expires_at,
        }


def _http() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=15.0)


async def _call_github(method: str, url: str, **kwargs) -> dict:
    try:
        async with _http() as client:
            response = await client.request(method, url, **kwargs)
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        # `from None`: the original error may quote the request or the response.
        raise GitHubUnavailable(type(exc).__name__) from None
    if not isinstance(data, dict) or response.status_code >= 500:
        raise GitHubUnavailable(f"HTTP {response.status_code}")
    if data.get("error"):  # the token endpoint reports errors with status 200
        raise GitHubRejected(str(data["error"]))
    if response.status_code >= 400:
        raise GitHubRejected(f"HTTP {response.status_code}")
    return data


async def _request_tokens(**params: str) -> TokenSet:
    settings = get_settings()
    asked_at = _now()
    data = await _call_github(
        "POST",
        TOKEN_URL,
        headers={"Accept": "application/json"},
        data={
            "client_id": settings.github_app_client_id,
            "client_secret": settings.github_app_client_secret,
            **params,
        },
    )
    if not data.get("access_token"):
        raise GitHubUnavailable("no access token in the answer")

    def expires(key: str) -> datetime | None:
        return asked_at + timedelta(seconds=int(data[key])) if data.get(key) else None

    return TokenSet(
        access_token=data["access_token"],
        access_expires_at=expires("expires_in"),
        refresh_token=data.get("refresh_token"),
        refresh_expires_at=expires("refresh_token_expires_in"),
    )


async def exchange_code(code: str, verifier: str) -> TokenSet:
    """Trade the callback's code for tokens. GitHub checks the PKCE verifier here."""
    return await _request_tokens(
        code=code, code_verifier=verifier, redirect_uri=get_settings().github_callback_url
    )


async def fetch_profile(access_token: str) -> dict:
    """The user's profile as values for the users table."""
    data = await _call_github(
        "GET",
        USER_URL,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    if not data.get("id") or not data.get("login"):
        raise GitHubUnavailable("no user in the answer")
    return {
        "github_id": data["id"],
        "login": data["login"],
        "name": data.get("name") or None,
        "avatar_url": data.get("avatar_url") or None,
    }


async def get_github_token(user_id: uuid.UUID) -> str:
    """A working GitHub access token of the user, refreshed if it is about to expire.

    For server-side use only: never return it from a route. Raises GitHubLoginRequired when the
    user has to sign in again.
    """
    # Its own session: the commit below must not touch the caller's transaction.
    async with SessionLocal() as session:
        row = await session.get(GitHubToken, user_id)
        if row is not None and _needs_refresh(row):
            # GitHub's refresh token works once, so two refreshes at a time would break the login.
            # The second caller waits here and then finds the token already renewed.
            row = await session.scalar(
                select(GitHubToken)
                .where(GitHubToken.user_id == user_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if row is not None and _needs_refresh(row):
                await _refresh(session, row)
        if row is None:
            raise GitHubLoginRequired("no GitHub token stored")
        try:
            return _decrypt(row.access_token_encrypted)
        except InvalidToken:
            raise GitHubLoginRequired("TOKEN_ENCRYPTION_KEY has changed") from None


def _needs_refresh(row: GitHubToken) -> bool:
    expires_at = row.access_token_expires_at
    return expires_at is not None and expires_at <= _now() + REFRESH_MARGIN


async def _refresh(session: AsyncSession, row: GitHubToken) -> None:
    """Renew both tokens of a row locked by the caller, and commit."""
    if row.refresh_token_encrypted is None or (
        row.refresh_token_expires_at is not None and row.refresh_token_expires_at <= _now()
    ):
        raise GitHubLoginRequired("the refresh token has expired")
    try:
        refresh_token = _decrypt(row.refresh_token_encrypted)
    except InvalidToken:
        raise GitHubLoginRequired("TOKEN_ENCRYPTION_KEY has changed") from None
    try:
        tokens = await _request_tokens(grant_type="refresh_token", refresh_token=refresh_token)
    except GitHubRejected as exc:
        if exc.code != "bad_refresh_token":
            raise
        await session.delete(row)
        await session.commit()
        raise GitHubLoginRequired("GitHub no longer accepts the refresh token") from None
    for column, value in tokens.columns().items():
        setattr(row, column, value)
    await session.commit()


def is_allowed(login: str) -> bool:
    """Whether ALLOWED_GITHUB_LOGINS has this login. An empty list allows nobody."""
    return login.lower() in get_settings().allowed_logins


# --- Sessions -----------------------------------------------------------------------------


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def sign_in(session: AsyncSession, profile: dict, tokens: TokenSet) -> str:
    """Save the user, their GitHub tokens and a new session. Returns the session token."""
    user_id = await session.scalar(
        insert(User)
        .values(id=uuid.uuid4(), **profile)
        .on_conflict_do_update(index_elements=[User.github_id], set_=profile)
        .returning(User.id)
    )
    columns = tokens.columns()
    await session.execute(
        insert(GitHubToken)
        .values(user_id=user_id, **columns)
        .on_conflict_do_update(index_elements=[GitHubToken.user_id], set_=columns)
    )
    await session.execute(delete(UserSession).where(UserSession.expires_at <= _now()))
    token = secrets.token_urlsafe(32)
    session.add(
        UserSession(token_hash=_hash(token), user_id=user_id, expires_at=_now() + SESSION_TTL)
    )
    await session.commit()
    return token


async def sign_out(session: AsyncSession, token: str) -> None:
    await session.execute(delete(UserSession).where(UserSession.token_hash == _hash(token)))
    await session.commit()


# --- Route guards -------------------------------------------------------------------------


async def current_user(request: Request, session: AsyncSession = Depends(get_session)) -> User:
    """The signed-in user, or 401.

    The list of allowed logins is checked on every request, so removing someone from it also
    ends the sessions they already have.
    """
    token = request.cookies.get(SESSION_COOKIE)
    user = None
    if token:
        user = await session.scalar(
            select(User)
            .join(UserSession, UserSession.user_id == User.id)
            .where(UserSession.token_hash == _hash(token), UserSession.expires_at > _now())
        )
    if user is None or not is_allowed(user.login):
        raise HTTPException(status_code=401, detail="Sign in with GitHub first")
    return user


def check_origin(request: Request) -> None:
    """403 for a changing request that does not come from our own site (CSRF).

    Browsers always send Origin with a POST, so a missing header is refused too.
    """
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if request.headers.get("origin") not in get_settings().trusted_origins:
        raise HTTPException(status_code=403, detail="Origin not allowed")
