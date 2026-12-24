import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.main import check_database
from tests.conftest import alembic, create_database, database_url

pytestmark = pytest.mark.anyio


# What create_all made before Alembic.
OLD_COLUMNS = "id, text, status, branch, preview_url, pr_number, created_at"
OLD_SCHEMA = [
    """CREATE TABLE requests (
        id UUID NOT NULL PRIMARY KEY, text TEXT NOT NULL, status VARCHAR(9) NOT NULL,
        branch VARCHAR(255), preview_url VARCHAR(1024), pr_number INTEGER,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL)""",
    """CREATE TABLE events (
        id UUID NOT NULL PRIMARY KEY,
        request_id UUID NOT NULL REFERENCES requests (id) ON DELETE CASCADE,
        ts TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        source VARCHAR(64) NOT NULL, level VARCHAR(16) NOT NULL, text TEXT NOT NULL)""",
    "CREATE INDEX ix_events_request_id_ts ON events (request_id, ts)",
]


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
    request_id = uuid.uuid4()
    async with engine.begin() as conn:
        for statement in OLD_SCHEMA:
            await conn.execute(text(statement))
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
            requests = (await conn.execute(text(f"SELECT {OLD_COLUMNS} FROM requests"))).all()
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


async def test_old_versions_get_their_dates_and_addresses(make_engine):
    """What the events of old requests say, for going back to them (0008)."""
    engine = make_engine("versions")
    alembic("upgrade", "0007", database="versions")
    lived, broke, draft, bare = (uuid.uuid4() for _ in range(4))
    rows = [(lived, "live"), (broke, "failed"), (draft, "review"), (bare, "live")]
    said = [
        (lived, 1, "Merged PR #7 into main · abcdef1"),
        (lived, 2, "Production is live · https://one.example"),
        (lived, 3, "Production is live · https://two.example"),
        (broke, 4, "Merged PR #8 into main · abcdef2"),
        (draft, 5, "Preview ready"),
    ]
    async with engine.begin() as conn:
        for id_, status in rows:
            await conn.execute(
                text("INSERT INTO requests (id, text, status, created_at) VALUES (:i, 'x', :s, '2026-01-01Z')"),
                {"i": id_, "s": status},
            )
        for id_, day, words in said:
            await conn.execute(
                text(
                    "INSERT INTO events (id, request_id, source, level, text, ts) "
                    "VALUES (:e, :i, 'pass', 'info', :t, make_timestamptz(2026, 2, :d, 0, 0, 0, 'UTC'))"
                ),
                {"e": uuid.uuid4(), "i": id_, "t": words, "d": day},
            )
    alembic("upgrade", "head", database="versions")
    async with engine.connect() as conn:
        found = await conn.execute(text("SELECT id, merged_at, deploy_url, merge_sha FROM requests"))
        got = {r.id: (r.merged_at and (r.merged_at.month, r.merged_at.day), r.deploy_url) for r in found}
    assert got == {
        lived: ((2, 1), "https://two.example"),
        broke: ((2, 4), None),
        draft: (None, None),
        bare: ((1, 1), None),
    }
    alembic("downgrade", "0007", database="versions")
