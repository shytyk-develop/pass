import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import Base
from app.main import check_database
from tests.conftest import alembic, create_database, database_url

pytestmark = pytest.mark.anyio


@pytest.fixture
async def make_engine():
    engines = []

    def make(name: str):
        create_database(name)
        engines.append(create_async_engine(database_url(name)))
        return engines[-1]

    yield make
    for engine in engines:
        await engine.dispose()


async def test_migrations_match_the_models(make_engine):
    engine = make_engine("fresh")
    with pytest.raises(RuntimeError, match="alembic upgrade head"):
        await check_database(engine)
    alembic("upgrade", "head", database="fresh")
    await check_database(engine)
    alembic("check", database="fresh")  # fails if a model has something the migrations lack


async def test_existing_database_keeps_its_data(make_engine):
    """A database that create_all made before Alembic: only requests and events."""
    engine = make_engine("existing")
    old = [Base.metadata.tables["requests"], Base.metadata.tables["events"]]
    request_id = uuid.uuid4()
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=old))
        await conn.execute(
            text("INSERT INTO requests (id, text, status) VALUES (:id, 'old request', 'deploying')"),
            {"id": request_id},
        )
        await conn.execute(
            text(
                "INSERT INTO events (id, request_id, source, level, text) "
                "VALUES (:id, :request_id, 'pass', 'info', 'old event')"
            ),
            {"id": uuid.uuid4(), "request_id": request_id},
        )

    async def rows():
        async with engine.connect() as conn:
            requests = (await conn.execute(text("SELECT * FROM requests"))).all()
            events = (await conn.execute(text("SELECT * FROM events"))).all()
            return requests, events

    before = await rows()
    assert len(before[0]) == len(before[1]) == 1

    alembic("upgrade", "head", database="existing")
    alembic("check", database="existing")
    assert await rows() == before

    # Even a full rollback leaves the old tables in place.
    alembic("downgrade", "base", database="existing")
    alembic("upgrade", "head", database="existing")
    assert await rows() == before
