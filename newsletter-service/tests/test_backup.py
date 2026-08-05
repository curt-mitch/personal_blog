import base64

import pytest
from nacl.public import PrivateKey
from sqlalchemy import select

from app import backup
from app.models import Issue, Subscriber, SubscriberStatus


def test_seal_unseal_round_trip():
    priv = PrivateKey.generate()
    pub_b64 = base64.b64encode(bytes(priv.public_key)).decode()
    priv_b64 = base64.b64encode(bytes(priv)).decode()

    plaintext = b'{"subscribers": ["a@b.com"]}'
    blob = backup.seal(plaintext, pub_b64)
    assert blob != plaintext  # actually encrypted
    assert backup.unseal(blob, priv_b64) == plaintext


def test_wrong_key_cannot_decrypt():
    pub = base64.b64encode(bytes(PrivateKey.generate().public_key)).decode()
    other = base64.b64encode(bytes(PrivateKey.generate())).decode()
    blob = backup.seal(b"secret", pub)
    with pytest.raises(Exception):
        backup.unseal(blob, other)


@pytest.mark.asyncio
async def test_build_export_shape_and_serialization(session_factory):
    async with session_factory() as s:
        s.add(Subscriber(email="a@example.com", status=SubscriberStatus.confirmed.value))
        s.add(Issue(subject="Issue 1", recipient_count=3))
        await s.commit()

    async with session_factory() as s:
        export = await backup.build_export(s)

    assert set(export["tables"]) == {"subscribers", "issues"}
    assert export["tables"]["subscribers"][0]["email"] == "a@example.com"
    # datetimes are serialized to ISO strings (JSON-safe)
    assert isinstance(export["tables"]["subscribers"][0]["created_at"], str)
    backup.serialize(export)  # must not raise


@pytest.mark.asyncio
async def test_export_restore_round_trip(session_factory):
    async with session_factory() as s:
        s.add(Subscriber(
            email="keep@example.com", status=SubscriberStatus.confirmed.value, source="website"
        ))
        s.add(Issue(subject="Older issue", recipient_count=10))
        await s.commit()
        export = await backup.build_export(s)

    # Restore into a *fresh* database.
    async with session_factory() as fresh:
        # emulate an empty DB by deleting existing rows first
        for row in (await fresh.execute(select(Subscriber))).scalars().all():
            await fresh.delete(row)
        for row in (await fresh.execute(select(Issue))).scalars().all():
            await fresh.delete(row)
        await fresh.commit()

        result = await backup.restore(fresh, export)
        assert result["subscribers_added"] == 1

    async with session_factory() as s:
        sub = (await s.execute(
            select(Subscriber).where(Subscriber.email == "keep@example.com")
        )).scalar_one()
        assert sub.status == SubscriberStatus.confirmed.value
        assert sub.source == "website"


@pytest.mark.asyncio
async def test_restore_is_idempotent_for_subscribers(session_factory):
    async with session_factory() as s:
        s.add(Subscriber(email="dupe@example.com", status=SubscriberStatus.pending.value))
        await s.commit()
        export = await backup.build_export(s)

    async with session_factory() as s:
        result = await backup.restore(s, export)  # already present
    assert result["subscribers_added"] == 0
