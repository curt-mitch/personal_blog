"""Thin async Postmark client (httpx). No SDK dependency."""

from typing import Any

import httpx

from app.config import Settings, get_settings

API_BASE = "https://api.postmarkapp.com"
BATCH_LIMIT = 500  # Postmark hard limit per /email/batch call


class PostmarkError(Exception):
    pass


def _headers(settings: Settings) -> dict[str, str]:
    return {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Postmark-Server-Token": settings.postmark_server_token,
    }


def _from(settings: Settings) -> str:
    return f"{settings.from_name} <{settings.from_email}>" if settings.from_name else settings.from_email


async def send_transactional(
    *,
    to: str,
    subject: str,
    html_body: str,
    text_body: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Send a single transactional message (used for confirmation emails)."""
    settings = settings or get_settings()
    payload: dict[str, Any] = {
        "From": _from(settings),
        "To": to,
        "Subject": subject,
        "HtmlBody": html_body,
        "TextBody": text_body,
        "MessageStream": settings.postmark_transactional_stream,
        # No reader tracking: no open pixel, no link rewriting.
        "TrackOpens": False,
        "TrackLinks": "None",
    }
    if settings.reply_to_email:
        payload["ReplyTo"] = settings.reply_to_email

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            f"{API_BASE}/email", json=payload, headers=_headers(settings)
        )
    if resp.status_code >= 400:
        raise PostmarkError(f"Postmark {resp.status_code}: {resp.text}")
    return resp.json()


def build_broadcast_message(
    *,
    to: str,
    subject: str,
    html_body: str,
    text_body: str,
    unsubscribe_url: str,
    settings: Settings,
) -> dict[str, Any]:
    """Build one message dict for a broadcast batch send."""
    return {
        "From": _from(settings),
        "To": to,
        "Subject": subject,
        "HtmlBody": html_body,
        "TextBody": text_body,
        "MessageStream": settings.postmark_broadcast_stream,
        # No reader tracking: no open pixel, no link rewriting.
        "TrackOpens": False,
        "TrackLinks": "None",
        "Headers": [
            {"Name": "List-Unsubscribe", "Value": f"<{unsubscribe_url}>"},
            {"Name": "List-Unsubscribe-Post", "Value": "List-Unsubscribe=One-Click"},
        ],
    }


async def send_batch(
    messages: list[dict[str, Any]], settings: Settings | None = None
) -> list[dict[str, Any]]:
    """Send up to BATCH_LIMIT messages via /email/batch. Returns per-message results."""
    settings = settings or get_settings()
    if len(messages) > BATCH_LIMIT:
        raise PostmarkError(f"batch exceeds Postmark limit of {BATCH_LIMIT}")
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            f"{API_BASE}/email/batch", json=messages, headers=_headers(settings)
        )
    if resp.status_code >= 400:
        raise PostmarkError(f"Postmark {resp.status_code}: {resp.text}")
    return resp.json()
