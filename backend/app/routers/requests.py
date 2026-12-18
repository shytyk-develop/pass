import asyncio
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_session
from app.models import Request, RequestStatus
from app.schemas import RequestCreate, RequestOut
from app.worker import run_request_job

logger = logging.getLogger("pass.api")
router = APIRouter(prefix="/requests", tags=["requests"])


@router.post("", response_model=RequestOut, status_code=201)
async def create_request(
    body: RequestCreate,
    session: AsyncSession = Depends(get_session),
) -> Request:
    req = Request(text=body.text.strip(), status=RequestStatus.thinking)
    session.add(req)
    await session.commit()
    await session.refresh(req)

    # Load empty events for response shape
    result = await session.execute(
        select(Request).where(Request.id == req.id).options(selectinload(Request.events))
    )
    req = result.scalar_one()

    task = asyncio.create_task(run_request_job(req.id))
    task.add_done_callback(
        lambda t: logger.error("Background job error: %s", t.exception())
        if not t.cancelled() and t.exception()
        else None
    )
    return req


@router.get("/{request_id}", response_model=RequestOut)
async def get_request(
    request_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> Request:
    result = await session.execute(
        select(Request).where(Request.id == request_id).options(selectinload(Request.events))
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Request not found")
    row.events.sort(key=lambda e: e.ts)
    return row
