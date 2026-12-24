import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app import auth
from app.config import get_settings
from app.db import get_session
from app.models import User
from app.schemas import UserOut

logger = logging.getLogger("pass.auth")
router = APIRouter(prefix="/auth", tags=["auth"])

NO_STORE = {"Cache-Control": "no-store"}


def _set_cookie(response: Response, name: str, value: str, ttl: timedelta) -> None:
    response.set_cookie(
        name,
        value,
        max_age=int(ttl.total_seconds()),
        path="/",
        httponly=True,
        samesite="lax",
        secure=get_settings().secure_cookies,
    )


def _clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(
        name, path="/", httponly=True, samesite="lax", secure=get_settings().secure_cookies
    )


def _to_workspace(error: str | None = None) -> RedirectResponse:
    """Back to the site, ending the login attempt. `error` lands in ?login_error=."""
    url = f"{get_settings().public_url}/workspace"
    if error:
        url += f"?login_error={error}"
    response = RedirectResponse(url, status_code=303, headers=NO_STORE)
    _clear_cookie(response, auth.LOGIN_COOKIE)
    return response


@router.get("/github/login", status_code=303, response_class=RedirectResponse)
async def github_login() -> Response:
    """Send the browser to GitHub."""
    if not auth.is_configured():
        logger.error(
            "GitHub sign-in needs GITHUB_APP_CLIENT_ID, GITHUB_APP_CLIENT_SECRET "
            "and a valid TOKEN_ENCRYPTION_KEY"
        )
        raise HTTPException(status_code=503, detail="GitHub sign-in is not configured")
    attempt = auth.LoginAttempt.new()
    response = RedirectResponse(attempt.authorize_url(), status_code=303, headers=NO_STORE)
    _set_cookie(response, auth.LOGIN_COOKIE, attempt.to_cookie(), auth.LOGIN_TTL)
    return response


@router.get("/github/callback", status_code=303, response_class=RedirectResponse)
async def github_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> Response:
    """GitHub sends the browser back here.

    Always redirects to the workspace. On failure it adds ?login_error=: `state` (the attempt is
    unknown, expired or not from this browser), `denied` (cancelled on GitHub), `not_allowed`
    (the login is not in ALLOWED_GITHUB_LOGINS) or `github`.
    """
    if not auth.is_configured():
        raise HTTPException(status_code=503, detail="GitHub sign-in is not configured")
    attempt = auth.LoginAttempt.from_cookie(request.cookies.get(auth.LOGIN_COOKIE))
    if attempt is None or not attempt.matches(state):
        return _to_workspace("state")
    if error or not code:
        return _to_workspace("denied" if error == "access_denied" else "github")

    try:
        tokens = await auth.exchange_code(code, attempt.verifier)
        profile = await auth.fetch_profile(tokens.access_token)
    except auth.AuthError as exc:
        logger.warning("GitHub sign-in failed: %s: %s", type(exc).__name__, exc)
        return _to_workspace("github")
    if not auth.is_allowed(profile["login"]):
        # Nothing about this person is saved, their GitHub tokens included.
        logger.warning("Sign-in refused: %s is not in ALLOWED_GITHUB_LOGINS", profile["login"])
        return _to_workspace("not_allowed")

    old_token = request.cookies.get(auth.SESSION_COOKIE)
    if old_token:
        await auth.sign_out(session, old_token)
    token = await auth.sign_in(session, profile, tokens)
    response = _to_workspace()
    _set_cookie(response, auth.SESSION_COOKIE, token, auth.SESSION_TTL)
    return response


@router.get("/me", response_model=UserOut)
async def me(response: Response, user: User = Depends(auth.current_user)) -> User:
    response.headers.update(NO_STORE)
    return user


@router.post("/logout", status_code=204, dependencies=[Depends(auth.check_origin)])
async def logout(request: Request, session: AsyncSession = Depends(get_session)) -> Response:
    """End this browser's session. Safe to repeat."""
    token = request.cookies.get(auth.SESSION_COOKIE)
    if token:
        await auth.sign_out(session, token)
    response = Response(status_code=204)
    _clear_cookie(response, auth.SESSION_COOKIE)
    return response
