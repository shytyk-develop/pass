"""Which server process works on which request.

GitHub goes on without Pass, so a request must not be lost when the server restarts. The process
that works on a request writes its id and a deadline into the row and keeps moving the deadline.
Once the deadline has passed, any other process may take the request over; app/worker.py then
carries on from what the database and GitHub say.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Coroutine
from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select, update

from app.db import SessionLocal
from app.models import Request, RequestStatus
from app.worker import run_request_job, run_ship_job

logger = logging.getLogger("pass.jobs")

LEASE = timedelta(seconds=60)
RENEW_EVERY = 20.0  # seconds

UNFINISHED = (
    RequestStatus.thinking,
    RequestStatus.queued,
    RequestStatus.working,
    RequestStatus.building,
    RequestStatus.deploying,
)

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


async def run(request_id: uuid.UUID) -> None:
    me = uuid.uuid4()
    if not await _claim(request_id, me):
        return
    work = asyncio.create_task(_work(request_id))
    renewal = asyncio.create_task(_keep_claim(request_id, me, work))
    try:
        await work
    finally:
        renewal.cancel()
        # Also when this server shuts down: the next one then need not wait for the deadline.
        await _update_claim(request_id, me, watched_by=None, watched_until=None)


async def _work(request_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        status = await session.scalar(select(Request.status).where(Request.id == request_id))
    if status == RequestStatus.deploying:
        await run_ship_job(request_id)
    else:
        await run_request_job(request_id)


async def _claim(request_id: uuid.UUID, me: uuid.UUID) -> bool:
    async with SessionLocal() as session:
        result = await session.execute(
            update(Request)
            .where(
                Request.id == request_id,
                Request.status.in_(UNFINISHED),
                or_(Request.watched_until.is_(None), Request.watched_until < func.now()),
            )
            .values(watched_by=me, watched_until=func.now() + LEASE)
        )
        await session.commit()
        return bool(result.rowcount)


async def _update_claim(request_id: uuid.UUID, me: uuid.UUID, **values: Any) -> bool:
    async with SessionLocal() as session:
        result = await session.execute(
            update(Request)
            .where(Request.id == request_id, Request.watched_by == me)
            .values(**values)
        )
        await session.commit()
        return bool(result.rowcount)


async def _keep_claim(request_id: uuid.UUID, me: uuid.UUID, work: asyncio.Task) -> None:
    while True:
        await asyncio.sleep(RENEW_EVERY)
        try:
            mine = await _update_claim(request_id, me, watched_until=func.now() + LEASE)
        except Exception as exc:
            logger.warning("Claim on %s not renewed: %r", request_id, exc)
            continue
        if not mine:
            logger.warning("Request %s was taken over by another process", request_id)
            work.cancel()
            return


async def pick_up() -> None:
    """After a start: carry on with everything the previous process left unfinished."""
    while True:
        try:
            async with SessionLocal() as session:
                rows = (
                    await session.execute(
                        select(
                            Request.id,
                            func.coalesce(Request.watched_until < func.now(), True).label("free"),
                        ).where(Request.status.in_(UNFINISHED), Request.site_id.is_not(None))
                    )
                ).all()
        except Exception as exc:
            logger.warning("Can't look for unfinished requests yet: %r", exc)
        else:
            for row in rows:
                if row.free:
                    start(row.id)
            if all(row.free for row in rows):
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
