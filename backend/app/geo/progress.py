"""Which pages of a site have been read, noted while a check still goes on: the window shows them as they come."""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.db import SessionLocal
from app.models import GeoReport

logger = logging.getLogger("pass.geo")

TELL_EVERY = 1.0  # seconds
MAX_OPENED = 200  # addresses that are kept


class Opened:
    """The addresses in the order in which they were read, each once. And how many pages are still to be read."""

    def __init__(self) -> None:
        self._seen: dict[str, None] = {}
        self.left = 0

    def expect(self, left: int) -> None:
        self.left = left

    def add(self, address: str) -> None:
        self._seen.setdefault(address)

    def tried(self) -> None:
        """One page less to go, whether it could be read or not."""
        self.left = max(0, self.left - 1)

    def all(self) -> list[str]:
        return list(self._seen)[:MAX_OPENED]


async def _note(report_id: uuid.UUID, opened: list[str], left: int) -> None:
    async with SessionLocal() as session:
        report = await session.get(GeoReport, report_id, with_for_update=True)
        if report is not None and report.status == "running":
            report.data = {**report.data, "opened": opened, "left": left}
        await session.commit()


async def _keep_telling(report_id: uuid.UUID, opened: Opened, over: asyncio.Event) -> None:
    told: tuple[list[str], int] = ([], 0)
    while True:
        try:
            async with asyncio.timeout(TELL_EVERY):
                await over.wait()
            return
        except TimeoutError:
            pass
        if (now := (opened.all(), opened.left)) == told:
            continue
        told = now
        try:
            await _note(report_id, *now)
        except Exception:
            # It is only for show. The check goes on, and its end brings all of them.
            logger.warning("Check %s: can't note what has been read", report_id, exc_info=True)


@asynccontextmanager
async def telling(report_id: uuid.UUID, opened: Opened) -> AsyncIterator[None]:
    """While the site is being read, what `opened` knows is noted for the window."""
    over = asyncio.Event()
    task = asyncio.create_task(_keep_telling(report_id, opened, over))
    try:
        yield
    finally:
        over.set()
        await asyncio.gather(task, return_exceptions=True)
