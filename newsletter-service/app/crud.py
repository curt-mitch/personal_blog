"""Subscriber persistence helpers, kept free of HTTP concerns."""

import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ErrorEvent, Subscriber, SubscriberStatus

# Redact embedded credentials (e.g. postgres://user:pass@host) from any text we
# persist, and cap the stored length — data minimization for the error log.
_CRED_RE = re.compile(r"(://)[^:/@\s]+:[^@/\s]+@")
_MAX_DETAIL = 500


def _sanitize_detail(text: str | None) -> str:
    return _CRED_RE.sub(r"\1***:***@", text or "")[:_MAX_DETAIL]


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def get_by_email(session: AsyncSession, email: str) -> Subscriber | None:
    result = await session.execute(
        select(Subscriber).where(Subscriber.email == email.lower())
    )
    return result.scalar_one_or_none()


async def upsert_pending(session: AsyncSession, email: str, source: str | None) -> Subscriber:
    """Create a pending subscriber, or reset an existing one to pending.

    Idempotent: re-subscribing an unsubscribed address re-opens it as pending so
    a fresh confirmation email is sent. An already-confirmed address is left as-is.
    """
    email = email.lower()
    sub = await get_by_email(session, email)
    if sub is None:
        sub = Subscriber(email=email, status=SubscriberStatus.pending.value, source=source)
        session.add(sub)
    elif sub.status != SubscriberStatus.confirmed.value:
        sub.status = SubscriberStatus.pending.value
        sub.unsubscribed_at = None
        if source:
            sub.source = source
    await session.flush()
    return sub


async def confirm(session: AsyncSession, email: str) -> Subscriber | None:
    sub = await get_by_email(session, email)
    if sub is None:
        return None
    if sub.status != SubscriberStatus.confirmed.value:
        sub.status = SubscriberStatus.confirmed.value
        sub.confirmed_at = _now()
    return sub


async def unsubscribe(session: AsyncSession, email: str) -> Subscriber | None:
    sub = await get_by_email(session, email)
    if sub is None:
        return None
    if sub.status != SubscriberStatus.unsubscribed.value:
        sub.status = SubscriberStatus.unsubscribed.value
        sub.unsubscribed_at = _now()
    return sub


async def mark_status(session: AsyncSession, email: str, status: SubscriberStatus) -> Subscriber | None:
    """Used by webhook sync for bounces/complaints."""
    sub = await get_by_email(session, email)
    if sub is None:
        return None
    sub.status = status.value
    if status == SubscriberStatus.unsubscribed:
        sub.unsubscribed_at = _now()
    return sub


async def log_error(
    session: AsyncSession,
    *,
    context: str,
    error_type: str,
    detail: str,
    email: str | None = None,
) -> ErrorEvent:
    """Persist a system error for later review. detail is truncated defensively."""
    event = ErrorEvent(
        context=context[:50],
        error_type=error_type[:100],
        detail=_sanitize_detail(detail),
        email=email.lower() if email else None,
    )
    session.add(event)
    await session.flush()
    return event


async def list_confirmed(session: AsyncSession) -> list[Subscriber]:
    result = await session.execute(
        select(Subscriber)
        .where(Subscriber.status == SubscriberStatus.confirmed.value)
        .order_by(Subscriber.id)
    )
    return list(result.scalars().all())
