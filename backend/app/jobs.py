"""Which server process works on which request, on which audit of a site, and on which look at the AI answers.

GitHub goes on without Pass, so neither must be lost when the server restarts. The process that works on one
writes its id and a deadline into the row and keeps moving the deadline. Once the deadline has passed, any
other process may take it over; app/worker.py, app/geo/audit_job.py and app/geo/answers_job.py then carry on from
what the database and GitHub say.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable, Coroutine
from datetime import timedelta
from functools import partial
from typing import Any

from sqlalchemy import ColumnElement, Select, func, or_, select, update

from app.db import SessionLocal
from app.geo import reports
from app.geo.audit_job import run_audit_job
from app.geo.answers import ANSWERS
from app.geo.answers_job import run_answers_job
from app.geo.audits import AUDIT, RUNNING
from app.models import UNFINISHED, GeoReport, Request, RequestStatus
from app.worker import run_request_job, run_ship_job

logger = logging.getLogger("pass.jobs")

LEASE = timedelta(seconds=60)
RENEW_EVERY = 20.0  # seconds

# asyncio keeps only weak references to tasks; hold them until they finish.
_tasks: set[asyncio.Task] = set()


def _spawn(job: Coroutine[Any, Any, None]) -> None:
    def done(task: asyncio.Task) -> None:
        _tasks.discard(task)
        if not task.cancelled() and task.exception():
            logger.error("Background job error: %r", task.exception())

    task = asyncio.create_task(job)
    _tasks.add(task)
    task.add_done_callback(done)


def start(request_id: uuid.UUID) -> None:
    """Work on the request in the background, unless somebody does already."""
    _spawn(run(request_id))


def check_site(report_id: uuid.UUID, again: bool = False) -> None:
    """Read the live site for a GEO report that was just started (app/geo/reports.py)."""
    _spawn(reports.run(report_id, again))


async def run(request_id: uuid.UUID) -> None:
    if await _hold(Request, request_id, _work):  # and not before the claim is given up: Approve can be pressed again at once
        await _check_again(request_id)


def start_geo(report_id: uuid.UUID) -> None:
    """Work on an audit or on AI answers in the background, unless somebody does already."""
    _spawn(run_geo(report_id))


async def run_geo(report_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        kind = await session.scalar(select(GeoReport.kind).where(GeoReport.id == report_id))
    await _hold(GeoReport, report_id, run_answers_job if kind == ANSWERS else partial(run_audit_job, start=start_geo))


Kind = type[Request] | type[GeoReport]


def _unfinished(kind: Kind) -> ColumnElement[bool]:
    if kind is Request:
        return Request.status.in_(UNFINISHED) & Request.site_id.is_not(None)
    return GeoReport.kind.in_((AUDIT, ANSWERS)) & (GeoReport.status == RUNNING)


async def _hold(kind: Kind, row_id: uuid.UUID, job: Callable[[uuid.UUID], Awaitable[Any]]) -> Any:
    """Do the job while holding the claim on the row. None: somebody else does it."""
    me = uuid.uuid4()
    if not await _claim(kind, row_id, me):
        return None
    work = asyncio.ensure_future(job(row_id))
    renewal = asyncio.create_task(_keep_claim(kind, row_id, me, work))
    try:
        return await work
    finally:
        renewal.cancel()
        # Also when this server shuts down: the next one then need not wait for the deadline.
        await _update_claim(kind, row_id, me, watched_by=None, watched_until=None)


async def _work(request_id: uuid.UUID) -> bool:
    """Whether it was about publishing."""
    async with SessionLocal() as session:
        status = await session.scalar(select(Request.status).where(Request.id == request_id))
    if status == RequestStatus.deploying:
        await run_ship_job(request_id)
        return True
    await run_request_job(request_id)
    return False


async def _check_again(request_id: uuid.UUID) -> None:
    """A change went live, so what the last GEO check said may be over. The request itself is done:
    whatever happens here, it stays live."""
    try:
        async with SessionLocal() as session:
            site_id = await session.scalar(select(Request.site_id).where(Request.id == request_id))
            report_id = site_id and await reports.start_again(session, site_id)
        if report_id:
            check_site(report_id, again=True)
    except Exception:
        # Opening the GEO window tries once more.
        logger.exception("No new check after request %s", request_id)


async def _claim(kind: Kind, row_id: uuid.UUID, me: uuid.UUID) -> bool:
    async with SessionLocal() as session:
        result = await session.execute(
            update(kind)
            .where(
                kind.id == row_id,
                _unfinished(kind),
                or_(kind.watched_until.is_(None), kind.watched_until < func.now()),
            )
            .values(watched_by=me, watched_until=func.now() + LEASE)
        )
        await session.commit()
        return bool(result.rowcount)


async def _update_claim(kind: Kind, row_id: uuid.UUID, me: uuid.UUID, **values: Any) -> bool:
    async with SessionLocal() as session:
        result = await session.execute(
            update(kind).where(kind.id == row_id, kind.watched_by == me).values(**values)
        )
        await session.commit()
        return bool(result.rowcount)


async def _keep_claim(kind: Kind, row_id: uuid.UUID, me: uuid.UUID, work: asyncio.Future) -> None:
    while True:
        await asyncio.sleep(RENEW_EVERY)
        try:
            mine = await _update_claim(kind, row_id, me, watched_until=func.now() + LEASE)
        except Exception as exc:
            logger.warning("Claim on %s not renewed: %r", row_id, exc)
            continue
        if not mine:
            logger.warning("%s %s was taken over by another process", kind.__name__, row_id)
            work.cancel()
            return


def abandoned(kind: Kind, site_id: uuid.UUID) -> Select[tuple[uuid.UUID]]:
    """Work on this site that nobody does any more. A job can die without a restart, for example when the
    database is away for a while. New rows have no deadline yet; give their job the time to start."""
    deadline = func.coalesce(kind.watched_until, kind.created_at + LEASE)
    return select(kind.id).where(kind.site_id == site_id, _unfinished(kind), deadline < func.now())


async def pick_up() -> None:
    """After a start: carry on with everything the previous process left unfinished."""
    while True:
        try:
            rows = []
            async with SessionLocal() as session:
                for kind, carry_on in ((Request, start), (GeoReport, start_geo)):
                    free = func.coalesce(kind.watched_until < func.now(), True).label("free")
                    found = await session.execute(select(kind.id, free).where(_unfinished(kind)))
                    rows += [(row.free, carry_on, row.id) for row in found]
        except Exception as exc:
            logger.warning("Can't look for unfinished work yet: %r", exc)
        else:
            for free, carry_on, row_id in rows:
                if free:
                    carry_on(row_id)
            if all(free for free, _, _ in rows):
                return
        # During a deployment the previous process may still be alive, or may have been killed.
        await asyncio.sleep(LEASE.total_seconds())


def start_picking_up() -> None:
    _spawn(pick_up())


async def shutdown() -> None:
    tasks = list(_tasks)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
