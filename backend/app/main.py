import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine

from app import jobs
from app.auth import AuthError, GitHubLoginRequired
from app.config import get_settings
from app.db import engine
from app.github import GitHubError
from app.routers import auth, geo, health, requests, sites

logger = logging.getLogger("pass.api")


ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


async def check_database(db_engine: AsyncEngine) -> None:
    """Fail unless the database is reachable and has every migration.

    Tables are created only by `alembic upgrade head`, never here.
    """
    async with db_engine.connect() as conn:
        current = await conn.run_sync(lambda c: MigrationContext.configure(c).get_current_heads())
    expected = ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_heads()
    if set(current) != set(expected):
        raise RuntimeError(
            f"schema is at {', '.join(current) or 'no revision'}, the code expects "
            f"{', '.join(expected)}: run `alembic upgrade head` in backend/"
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db_ready = False
    try:
        await asyncio.wait_for(check_database(engine), timeout=25)
        app.state.db_ready = True
        logger.info("Database ready; schema is up to date")
    except Exception as exc:
        # Keep the API up so /docs and /health work even if Neon is cold/unreachable.
        logger.error(
            "Database check failed (%s: %s). "
            "Check DATABASE_URL in backend/.env (Neon Console → Connection string). "
            "/health and /docs still work; /auth and /requests need a working DB.",
            type(exc).__name__,
            exc,
        )
    jobs.start_picking_up()
    yield
    await jobs.shutdown()


settings = get_settings()

app = FastAPI(
    title="Pass API",
    description="Pass workspace backend. Open **/docs** for interactive Swagger UI.",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(sites.router)
app.include_router(geo.router)
app.include_router(requests.router)


@app.exception_handler(GitHubError)
@app.exception_handler(AuthError)
@app.exception_handler(httpx.HTTPError)
async def github_failed(request: Request, exc: Exception) -> JSONResponse:
    """A route could not get what it needed from GitHub."""
    logger.warning("%s %s: %s: %s", request.method, request.url.path, type(exc).__name__, exc)
    if isinstance(exc, GitHubLoginRequired) or getattr(exc, "status", None) == 401:
        # The token was revoked or has run out; the site shows the sign-in screen on a 401.
        return JSONResponse({"detail": "Sign in with GitHub again"}, status_code=401)
    reason = getattr(exc, "reason", None)
    detail = f"GitHub: {reason}" if reason else "Can't reach GitHub. Try again in a minute"
    return JSONResponse({"detail": detail}, status_code=502)
