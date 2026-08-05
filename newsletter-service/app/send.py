"""Manual newsletter send CLI.

Two content sources:

    # From a markdown file you write:
    python -m app.send --subject "March notes" --body issue.md

    # From the blog's RSS feed (full-content <content:encoded>) — the latest post:
    python -m app.send --from-rss https://curt-mitch.com/feed.xml

    # A specific, older feed item (0 = latest):
    python -m app.send --from-rss https://curt-mitch.com/feed.xml --index 2

Common flags: --dry-run (list recipients only), --test EMAIL (send only to you,
not logged as an issue), --subject (override the feed item's title).

Sends to all confirmed subscribers via Postmark's broadcast stream, batched
(<=500/request), with a per-recipient one-click unsubscribe link.
"""

import argparse
import asyncio
import sys
from pathlib import Path

from markdown_it import MarkdownIt

from app import crud
from app.config import Settings, get_settings
from app.db import get_sessionmaker
from app.emails import issue_email
from app.feed import fetch_feed
from app.models import Issue
from app.postmark import BATCH_LIMIT, PostmarkError, build_broadcast_message, send_batch
from app.tokens import PURPOSE_UNSUBSCRIBE, make_token

_md = MarkdownIt("commonmark", {"html": False, "linkify": True, "typographer": True})


def _chunk(items: list, size: int):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def _unsubscribe_url(email: str, settings: Settings) -> str:
    token = make_token(email, PURPOSE_UNSUBSCRIBE)
    return f"{settings.public_base_url}/unsubscribe?token={token}"


async def resolve_content(args, settings: Settings) -> tuple[str, str, str]:
    """Return (subject, content_html, content_text) from the chosen source."""
    if args.from_rss:
        items = await fetch_feed(args.from_rss)
        if not items:
            raise SystemExit(f"No items found in feed: {args.from_rss}")
        if args.index < 0 or args.index >= len(items):
            raise SystemExit(f"--index {args.index} out of range (feed has {len(items)} items)")
        item = items[args.index]
        subject = args.subject or item.title
        return subject, item.content_html, item.content_text

    # --body markdown path
    markdown_body = Path(args.body).read_text(encoding="utf-8")
    return args.subject, _md.render(markdown_body), markdown_body


async def run(
    *,
    subject: str,
    content_html: str,
    content_text: str,
    dry_run: bool,
    test_email: str | None,
    settings: Settings,
) -> int:
    async with get_sessionmaker()() as session:
        if test_email:
            recipients = [test_email.lower()]
        else:
            recipients = [s.email for s in await crud.list_confirmed(session)]

        if not recipients:
            print("No confirmed subscribers to send to.")
            return 0

        print(f"Subject : {subject}")
        print(f"Stream  : {settings.postmark_broadcast_stream}")
        print(f"From    : {settings.from_name} <{settings.from_email}>")
        print(
            f"Sending to {len(recipients)} recipient(s)"
            + (" [TEST]" if test_email else "")
            + (" [DRY RUN]" if dry_run else "")
        )

        if dry_run:
            for r in recipients[:10]:
                print(f"  - {r}")
            if len(recipients) > 10:
                print(f"  ... and {len(recipients) - 10} more")
            return 0

        sent = 0
        failed = 0
        aborted = False
        for batch in _chunk(recipients, BATCH_LIMIT):
            messages = []
            for email in batch:
                unsub = _unsubscribe_url(email, settings)
                html_body, text_body = issue_email(
                    subject=subject,
                    content_html=content_html,
                    content_text=content_text,
                    unsubscribe_url=unsub,
                    settings=settings,
                )
                messages.append(
                    build_broadcast_message(
                        to=email,
                        subject=subject,
                        html_body=html_body,
                        text_body=text_body,
                        unsubscribe_url=unsub,
                        settings=settings,
                    )
                )
            try:
                results = await send_batch(messages, settings=settings)
            except PostmarkError as exc:
                # A whole-batch failure (HTTP error / timeout). Stop and report
                # progress rather than crashing with a traceback mid-broadcast.
                print(f"  BATCH FAILED after {sent} sent: {exc}", file=sys.stderr)
                aborted = True
                break
            for email, result in zip(batch, results):
                if result.get("ErrorCode", 0) == 0:
                    sent += 1
                else:
                    failed += 1
                    print(f"  FAILED {email}: {result.get('Message')}", file=sys.stderr)

        print(f"Done. Sent={sent} Failed={failed}" + (" (ABORTED)" if aborted else ""))

        # Record the issue if anything went out, even on a partial/aborted send.
        if not test_email and sent:
            session.add(Issue(subject=subject, recipient_count=sent))
            await session.commit()
        return 0 if failed == 0 and not aborted else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Send a newsletter issue via Postmark.")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--body", type=Path, help="Path to a markdown file to send")
    src.add_argument("--from-rss", metavar="URL", help="Blog RSS feed URL to send a post from")

    parser.add_argument("--index", type=int, default=0, help="Feed item index (0=latest, default)")
    parser.add_argument("--subject", help="Subject line (required with --body; overrides feed title)")
    parser.add_argument("--dry-run", action="store_true", help="List recipients without sending")
    parser.add_argument("--test", metavar="EMAIL", help="Send only to this address (no issue logged)")
    args = parser.parse_args()

    if args.body:
        if not args.subject:
            parser.error("--subject is required when using --body")
        if not args.body.exists():
            parser.error(f"body file not found: {args.body}")

    settings = get_settings()
    # Fail fast if the config a send needs is missing (DATABASE_URL is enforced by
    # the Settings schema when get_settings() runs).
    settings.require("postmark_server_token", "secret_key", "from_email", "site_url", "public_base_url")
    subject, content_html, content_text = asyncio.run(resolve_content(args, settings))

    exit_code = asyncio.run(
        run(
            subject=subject,
            content_html=content_html,
            content_text=content_text,
            dry_run=args.dry_run,
            test_email=args.test,
            settings=settings,
        )
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
