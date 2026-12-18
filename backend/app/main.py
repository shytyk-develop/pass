import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import get_settings
from app.db import Base, engine
from app.routers import health, requests

logger = logging.getLogger("pass.api")


async def create_tables(db_engine: AsyncEngine) -> None:
    async with db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db_ready = False
    try:
        await asyncio.wait_for(create_tables(engine), timeout=25)
        app.state.db_ready = True
        logger.info("Database ready; tables ensured")
    except Exception as exc:
        # Keep the API up so /docs and /health work even if Neon is cold/unreachable.
        logger.error(
            "Database init failed (%s: %s). "
            "Check DATABASE_URL in backend/.env (Neon Console → Connection string). "
            "/health and /docs still work; /requests needs a working DB.",
            type(exc).__name__,
            exc,
        )
    yield


settings = get_settings()

app = FastAPI(
    title="Pass API",
    description="Pass workspace backend. Open **/docs** for interactive Swagger UI.",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(health.router)
app.include_router(requests.router)
