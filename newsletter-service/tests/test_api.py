import base64
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from app.models import ErrorEvent, Subscriber, SubscriberStatus
from app.tokens import PURPOSE_UNSUBSCRIBE, make_token


def _token_from_email(email_record: dict) -> str:
    for line in email_record["text"].splitlines():
        if "/confirm?token=" in line:
            return parse_qs(urlparse(line.strip()).query)["token"][0]
    raise AssertionError("no confirm link found in email")


async def _get(session_factory, email: str) -> Subscriber | None:
    async with session_factory() as s:
        res = await s.execute(select(Subscriber).where(Subscriber.email == email))
        return res.scalar_one_or_none()


@pytest.mark.asyncio
async def test_subscribe_creates_pending_and_sends_email(client, sent_emails, session_factory):
    resp = await client.post("/subscribe", json={"email": "Alice@Example.com"},
                             headers={"Accept": "application/json"})
    assert resp.status_code == 201
    assert resp.json()["ok"] is True

    sub = await _get(session_factory, "alice@example.com")  # stored lower-cased
    assert sub is not None
    assert sub.status == SubscriberStatus.pending.value
    assert len(sent_emails) == 1
    assert sent_emails[0]["to"] == "alice@example.com"


@pytest.mark.asyncio
async def test_confirm_flips_to_confirmed(client, sent_emails, session_factory):
    await client.post("/subscribe", json={"email": "bob@example.com"},
                      headers={"Accept": "application/json"})
    token = _token_from_email(sent_emails[0])

    resp = await client.get(f"/confirm?token={token}")
    assert resp.status_code == 200
    assert "subscribed" in resp.text.lower()

    sub = await _get(session_factory, "bob@example.com")
    assert sub.status == SubscriberStatus.confirmed.value
    assert sub.confirmed_at is not None


@pytest.mark.asyncio
async def test_invalid_confirm_token_rejected(client):
    resp = await client.get("/confirm?token=not-a-real-token")
    assert resp.status_code == 400
    assert "invalid" in resp.text.lower()


@pytest.mark.asyncio
async def test_duplicate_subscribe_is_idempotent_and_rate_limited(client, sent_emails, session_factory):
    await client.post("/subscribe", json={"email": "carol@example.com"},
                      headers={"Accept": "application/json"})
    # Immediate re-subscribe: still one row, and NO second email (resend cooldown).
    await client.post("/subscribe", json={"email": "carol@example.com"},
                      headers={"Accept": "application/json"})

    async with session_factory() as s:
        rows = (await s.execute(select(Subscriber).where(Subscriber.email == "carol@example.com"))).scalars().all()
    assert len(rows) == 1
    assert len(sent_emails) == 1  # confirmation not re-sent within the cooldown window


@pytest.mark.asyncio
async def test_confirmation_resends_after_cooldown(client, sent_emails, session_factory):
    from datetime import datetime, timedelta, timezone

    await client.post("/subscribe", json={"email": "nora@example.com"},
                      headers={"Accept": "application/json"})
    assert len(sent_emails) == 1

    # Simulate the cooldown elapsing by backdating confirmation_sent_at.
    async with session_factory() as s:
        sub = (await s.execute(
            select(Subscriber).where(Subscriber.email == "nora@example.com")
        )).scalar_one()
        sub.confirmation_sent_at = datetime.now(timezone.utc) - timedelta(hours=1)
        await s.commit()

    await client.post("/subscribe", json={"email": "nora@example.com"},
                      headers={"Accept": "application/json"})
    assert len(sent_emails) == 2  # resent after cooldown expired


@pytest.mark.asyncio
async def test_honeypot_silently_accepted(client, sent_emails, session_factory):
    resp = await client.post(
        "/subscribe",
        json={"email": "spam@example.com", "website": "http://bot.example"},
        headers={"Accept": "application/json"},
    )
    assert resp.status_code == 201
    assert await _get(session_factory, "spam@example.com") is None
    assert sent_emails == []


@pytest.mark.asyncio
async def test_invalid_email_rejected(client, sent_emails, session_factory):
    resp = await client.post("/subscribe", json={"email": "not-an-email"},
                             headers={"Accept": "application/json"})
    assert resp.status_code == 400
    assert sent_emails == []


@pytest.mark.asyncio
async def test_confirmed_subscriber_not_re_emailed(client, sent_emails, session_factory):
    await client.post("/subscribe", json={"email": "dave@example.com"},
                      headers={"Accept": "application/json"})
    token = _token_from_email(sent_emails[0])
    await client.get(f"/confirm?token={token}")

    # Subscribing again should NOT send another confirmation.
    await client.post("/subscribe", json={"email": "dave@example.com"},
                      headers={"Accept": "application/json"})
    assert len(sent_emails) == 1


@pytest.mark.asyncio
async def test_unsubscribe_flips_status(client, sent_emails, session_factory):
    await client.post("/subscribe", json={"email": "erin@example.com"},
                      headers={"Accept": "application/json"})
    token = _token_from_email(sent_emails[0])
    await client.get(f"/confirm?token={token}")

    unsub_token = make_token("erin@example.com", PURPOSE_UNSUBSCRIBE)
    resp = await client.get(f"/unsubscribe?token={unsub_token}")
    assert resp.status_code == 200
    assert "deleted" in resp.text.lower()

    # Hard delete: the row is gone entirely, not just flagged.
    assert await _get(session_factory, "erin@example.com") is None


@pytest.mark.asyncio
async def test_postmark_failure_is_friendly_and_logged(client, failing_postmark, session_factory):
    resp = await client.post(
        "/subscribe", json={"email": "gina@example.com"}, headers={"Accept": "application/json"}
    )
    # Friendly "try again later" response, not a raw 500.
    assert resp.status_code == 503
    assert "administrator has been notified" in resp.json()["error"].lower()

    # Pending row was rolled back so the user can retry cleanly.
    assert await _get(session_factory, "gina@example.com") is None

    # A durable error record was written for the admin to review.
    async with session_factory() as s:
        events = (await s.execute(select(ErrorEvent))).scalars().all()
    assert len(events) == 1
    assert events[0].email == "gina@example.com"
    assert "postmark" in events[0].context.lower()
    assert events[0].error_type == "PostmarkError"


@pytest.mark.asyncio
async def test_postmark_failure_html_mode(client, failing_postmark):
    resp = await client.post("/subscribe", data={"email": "hank@example.com"})
    assert resp.status_code == 503
    assert "administrator has been notified" in resp.text.lower()


@pytest.mark.asyncio
async def test_webhook_requires_auth(client):
    resp = await client.post("/webhooks/postmark", json={"RecordType": "Bounce", "Email": "x@y.com"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_webhook_bounce_deletes_subscriber(client, sent_emails, session_factory):
    await client.post("/subscribe", json={"email": "frank@example.com"},
                      headers={"Accept": "application/json"})
    auth = base64.b64encode(b"postmark:test-webhook-secret").decode()
    resp = await client.post(
        "/webhooks/postmark",
        json={"RecordType": "Bounce", "Email": "frank@example.com"},
        headers={"Authorization": f"Basic {auth}"},
    )
    assert resp.status_code == 204
    # Suppression signals erase the address entirely.
    assert await _get(session_factory, "frank@example.com") is None
