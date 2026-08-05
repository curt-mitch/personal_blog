"""Encrypted, offsite logical backups (Layer 1 disaster recovery).

Exports the irreplaceable data (subscribers + issues) to JSON, seals it with a
NaCl public key so the running service can *encrypt* but never *decrypt* its own
backups, and uploads the blob to DigitalOcean Spaces. The private key stays
offline with the admin and is only needed to restore.

Subcommands:
    python -m app.backup keygen                 # one-time: make a keypair
    python -m app.backup run                     # take one backup now
    python -m app.backup schedule                # daily loop (used by the worker)
    python -m app.backup decrypt --key <priv> --in f.json.nacl --out f.json
    python -m app.backup restore --in f.json     # load a decrypted dump into the DB
"""

import argparse
import asyncio
import base64
import json
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from nacl.public import PrivateKey, PublicKey, SealedBox
from sqlalchemy import select

from app.config import Settings, get_settings
from app.db import get_sessionmaker
from app.logging_config import configure_logging, get_logger
from app.models import Issue, Subscriber

logger = get_logger("newsletter.backup")

_SUBSCRIBER_FIELDS = [
    "id", "email", "status", "source",
    "created_at", "confirmed_at", "confirmation_sent_at",
]
_ISSUE_FIELDS = ["id", "subject", "recipient_count", "sent_at"]


def _row(obj, fields: list[str]) -> dict:
    out = {}
    for f in fields:
        val = getattr(obj, f)
        out[f] = val.isoformat() if isinstance(val, datetime) else val
    return out


async def build_export(session) -> dict:
    """Collect the data-only export payload (schema lives in Alembic migrations)."""
    subs = (await session.execute(select(Subscriber).order_by(Subscriber.id))).scalars().all()
    issues = (await session.execute(select(Issue).order_by(Issue.id))).scalars().all()
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "note": "data-only dump; restore schema via alembic migrations first",
        "tables": {
            "subscribers": [_row(s, _SUBSCRIBER_FIELDS) for s in subs],
            "issues": [_row(i, _ISSUE_FIELDS) for i in issues],
        },
    }


def serialize(export: dict) -> bytes:
    return json.dumps(export, indent=2, sort_keys=True).encode("utf-8")


def seal(data: bytes, public_key_b64: str) -> bytes:
    """Public-key (anonymous) encryption — only the private key can open it."""
    box = SealedBox(PublicKey(base64.b64decode(public_key_b64)))
    return box.encrypt(data)


def unseal(blob: bytes, private_key_b64: str) -> bytes:
    box = SealedBox(PrivateKey(base64.b64decode(private_key_b64)))
    return box.decrypt(blob)


def _spaces_client(settings: Settings):
    # This talks to DigitalOcean Spaces, NOT AWS. Spaces is S3-API-compatible, so
    # boto3 (the standard S3 client) is the idiomatic way to use it: `endpoint_url`
    # points every request at DO (https://<region>.digitaloceanspaces.com), and the
    # `aws_access_key_id` / `aws_secret_access_key` params are just boto3's names —
    # they hold your Spaces key/secret, not AWS credentials.
    import boto3  # imported lazily so decrypt/keygen work without boto3 configured

    return boto3.client(
        "s3",
        region_name=settings.spaces_region,
        endpoint_url=settings.spaces_endpoint_url,
        aws_access_key_id=settings.spaces_key,
        aws_secret_access_key=settings.spaces_secret,
    )


def _object_key(settings: Settings, now: datetime) -> str:
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    return f"{settings.backup_prefix}/{now:%Y/%m}/newsletter-{stamp}.json.nacl"


def _require(settings: Settings) -> None:
    missing = [
        name
        for name, val in {
            "BACKUP_PUBLIC_KEY": settings.backup_public_key,
            "SPACES_BUCKET": settings.spaces_bucket,
            "SPACES_KEY": settings.spaces_key,
            "SPACES_SECRET": settings.spaces_secret,
            "SPACES_REGION/ENDPOINT": settings.spaces_endpoint_url,
        }.items()
        if not val
    ]
    if missing:
        raise SystemExit(f"backup misconfigured; missing: {', '.join(missing)}")


async def run_backup(settings: Settings) -> str:
    """Take one backup: export -> seal -> upload. Returns the object key."""
    _require(settings)
    async with get_sessionmaker()() as session:
        export = await build_export(session)
    plaintext = serialize(export)
    blob = seal(plaintext, settings.backup_public_key)

    now = datetime.now(timezone.utc)
    key = _object_key(settings, now)
    _spaces_client(settings).put_object(
        Bucket=settings.spaces_bucket,
        Key=key,
        Body=blob,
        ContentType="application/octet-stream",
    )
    counts = {t: len(rows) for t, rows in export["tables"].items()}
    logger.info("backup uploaded s3://%s/%s (%s, %d bytes)", settings.spaces_bucket, key, counts, len(blob))
    return key


def _seconds_until(target: time, now: datetime) -> float:
    nxt = now.replace(hour=target.hour, minute=target.minute, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds()


async def run_scheduler(settings: Settings) -> None:
    """Daily loop for the worker component. Errors are logged, never fatal."""
    hh, mm = (int(x) for x in settings.backup_schedule.split(":"))
    target = time(hour=hh, minute=mm)
    logger.info("backup scheduler started; daily at %02d:%02d UTC", hh, mm)
    while True:
        delay = _seconds_until(target, datetime.now(timezone.utc))
        logger.info("next backup in %.0f min", delay / 60)
        await asyncio.sleep(delay)
        try:
            await run_backup(settings)
        except Exception:  # noqa: BLE001 — a failed run must not kill the schedule
            logger.exception("scheduled backup failed; will retry next cycle")


async def restore(session, export: dict) -> dict:
    """Load a decrypted export into the DB. Idempotent for subscribers (by email)."""
    added_subs = 0
    for row in export["tables"].get("subscribers", []):
        existing = (
            await session.execute(select(Subscriber).where(Subscriber.email == row["email"]))
        ).scalar_one_or_none()
        if existing:
            continue
        session.add(Subscriber(**_parse_dt(row, _SUBSCRIBER_FIELDS, drop={"id"})))
        added_subs += 1

    added_issues = 0
    if not (await session.execute(select(Issue.id).limit(1))).first():
        for row in export["tables"].get("issues", []):
            session.add(Issue(**_parse_dt(row, _ISSUE_FIELDS, drop={"id"})))
            added_issues += 1

    await session.commit()
    return {"subscribers_added": added_subs, "issues_added": added_issues}


def _parse_dt(row: dict, fields: list[str], drop: set[str]) -> dict:
    out = {}
    for f in fields:
        if f in drop or f not in row:
            continue
        val = row[f]
        if val is not None and f.endswith(("_at",)):
            val = datetime.fromisoformat(val)
        out[f] = val
    return out


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _cmd_keygen() -> None:
    priv = PrivateKey.generate()
    pub_b64 = base64.b64encode(bytes(priv.public_key)).decode()
    priv_b64 = base64.b64encode(bytes(priv)).decode()
    print("Backup keypair generated.\n")
    print(f"BACKUP_PUBLIC_KEY (set in the service env):\n  {pub_b64}\n")
    print("PRIVATE KEY (store OFFLINE; needed only to restore — never deploy it):")
    print(f"  {priv_b64}")


def _cmd_decrypt(args) -> None:
    priv = args.key or _read_private_key_interactively()
    blob = Path(args.infile).read_bytes()
    plaintext = unseal(blob, priv)
    if args.outfile:
        Path(args.outfile).write_bytes(plaintext)
        print(f"decrypted -> {args.outfile}")
    else:
        sys.stdout.buffer.write(plaintext)


def _read_private_key_interactively() -> str:
    import getpass

    return getpass.getpass("Backup private key (base64): ").strip()


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="Encrypted newsletter backups.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("keygen", help="Generate a backup keypair")
    sub.add_parser("run", help="Take one backup now")
    sub.add_parser("schedule", help="Run the daily backup scheduler (worker)")

    p_dec = sub.add_parser("decrypt", help="Decrypt a downloaded backup")
    p_dec.add_argument("--in", dest="infile", required=True)
    p_dec.add_argument("--out", dest="outfile")
    p_dec.add_argument("--key", help="base64 private key (or prompt if omitted)")

    p_res = sub.add_parser("restore", help="Load a decrypted JSON dump into the DB")
    p_res.add_argument("--in", dest="infile", required=True)

    args = parser.parse_args()

    # keygen/decrypt run offline and need no configuration, so only load settings
    # (which requires DATABASE_URL) for the commands that actually touch the service.
    if args.command == "keygen":
        _cmd_keygen()
    elif args.command == "decrypt":
        _cmd_decrypt(args)
    elif args.command == "run":
        asyncio.run(run_backup(get_settings()))
    elif args.command == "schedule":
        asyncio.run(run_scheduler(get_settings()))
    elif args.command == "restore":
        export = json.loads(Path(args.infile).read_text())
        result = asyncio.run(_restore_entrypoint(export))
        print(f"restored: {result}")


async def _restore_entrypoint(export: dict) -> dict:
    async with get_sessionmaker()() as session:
        return await restore(session, export)


if __name__ == "__main__":
    main()
