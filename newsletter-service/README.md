# Newsletter Service

A small, self-contained **Postmark-backed newsletter service** for
[A Marvelous Balance](https://curt-mitch.com). It owns the three things Postmark
does not: **subscriber storage**, a **double opt-in** flow, and a **manual
broadcast send**. It is intentionally framework-agnostic (FastAPI + HTML/HTMX +
Postgres) so it works with today's Next.js blog and ports unchanged to a future
HTMX site.

## Why a separate service?

`pliny` (used by the blog) doesn't support Postmark, and Postmark is a send-only
API that does **not** store a subscriber list. So subscribers, confirmations, and
sends are handled here. See `../.claude/plans/humble-fluttering-flute.md` for the
full design rationale.

## Architecture

```
Browser ──form (fetch/HTMX)──▶ news.curt-mitch.com (FastAPI)
                                   ├── Postgres (subscribers, issues)
                                   └── Postmark (httpx)
                                         ├── transactional stream → confirmation emails
                                         └── broadcast stream     → newsletter issues
Postmark ──webhooks──▶ /webhooks/postmark (bounce / complaint / unsubscribe sync)
```

| Endpoint | Purpose |
|---|---|
| `GET /embed` | Canonical HTMX signup partial (portable artifact) |
| `POST /subscribe` | Create pending subscriber + send confirmation (JSON or form) |
| `GET /confirm?token=` | Double opt-in step 2 → `confirmed` |
| `GET/POST /unsubscribe?token=` | Unsubscribe (GET for humans, POST for one-click) |
| `POST /webhooks/postmark` | Sync bounces / complaints / unsubscribes |
| `GET /healthz` | Health check |

## Local development

```bash
cp .env.example .env          # POSTMARK_SERVER_TOKEN=POSTMARK_API_TEST sends nothing real
uv sync --extra dev           # or: uv pip install -e ".[dev]"

# Option A — full stack (service + Postgres) in Docker:
docker compose up --build

# Option B — run the app directly against a local Postgres:
alembic upgrade head
uv run uvicorn app.main:app --reload
```

Run the tests:

```bash
uv run pytest
```

The tests use in-memory SQLite and a mocked Postmark client, so no network or DB
is required.

## Sending an issue

Two content sources: a Markdown file you write, or the blog's RSS feed (which
carries full post HTML in `<content:encoded>`). The feed is the recommended
source — it keeps email and website identical and needs no re-authoring.

```bash
# From the RSS feed — the latest post:
uv run newsletter-send --from-rss https://curt-mitch.com/feed.xml

# A specific, older feed item (0 = latest):
uv run newsletter-send --from-rss https://curt-mitch.com/feed.xml --index 2

# From a hand-written Markdown file (subject required):
uv run newsletter-send --subject "July notes" --body issue.md

# Preview recipients without sending:
uv run newsletter-send --from-rss https://curt-mitch.com/feed.xml --dry-run

# Send to yourself first (not logged as an issue):
uv run newsletter-send --from-rss https://curt-mitch.com/feed.xml --test you@example.com
```

With `--from-rss`, the subject defaults to the post title (override with
`--subject`). Each recipient gets a personalised one-click unsubscribe link and
`List-Unsubscribe` headers. Sends go out via Postmark's **broadcast** stream in
batches of up to 500.

> The full-content feed is produced by the blog's `scripts/rss.mjs`
> (`<content:encoded>`). If a feed item ever lacks it, the sender falls back to
> the item's `<description>` (summary + link).

## Postmark account setup (one-time)

1. **Verify the sending domain** `curt-mitch.com`: add the DKIM + Return-Path
   (CNAME) records Postmark provides and confirm SPF. Required for deliverability
   and broadcast sending.
2. Confirm two **message streams** exist on the server: a transactional stream
   (default `outbound`) for confirmations and a **broadcast** stream for issues.
   Put their IDs in `POSTMARK_TRANSACTIONAL_STREAM` / `POSTMARK_BROADCAST_STREAM`.
3. Create a **Server API token** → `POSTMARK_SERVER_TOKEN`.
4. Add **webhooks** for Bounce, Spam Complaint, and Subscription Change pointing at
   `https://news.curt-mitch.com/webhooks/postmark`, secured with HTTP Basic Auth
   whose **password** equals `WEBHOOK_SECRET` (any username).
5. Set `FROM_EMAIL` to a verified address, e.g. `newsletter@curt-mitch.com`.

Generate secrets with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## Deploy (DigitalOcean App Platform)

`.do/app.yaml` describes the app + a managed Postgres DB. The container runs
`alembic upgrade head` on boot (`entrypoint.sh`) before starting gunicorn.

```bash
doctl apps create --spec .do/app.yaml
```

Then in the DO dashboard set the SECRET env vars (`POSTMARK_SERVER_TOKEN`,
`SECRET_KEY`, `WEBHOOK_SECRET`) and point `news.curt-mitch.com` at the app
(managed TLS is automatic).

## Error handling & reviewing failures

If a subscribe attempt fails server-side (e.g. Postmark is down), the user sees a
friendly "the site administrator has been notified — please try again later"
message (HTTP 503) instead of a raw error, and the pending row is rolled back so
they can retry cleanly. Every such failure is recorded two ways:

- **stdout** — captured by the platform. Locally: `docker compose logs -f web`.
  In production: `doctl apps logs <app-id> --type run --follow`.
- **`error_events` table** — a durable, queryable record for later review:

  ```sql
  SELECT created_at, context, email, error_type, detail
  FROM error_events ORDER BY created_at DESC LIMIT 50;
  ```

If `ADMIN_EMAIL` is set, non-Postmark failures also send a best-effort alert
email (skipped when Postmark itself is the failure, since that send would fail
too — the `error_events` record still captures it).

## Backups & disaster recovery

Two layers protect the subscriber list (the one asset that can't be regenerated —
Postmark doesn't store it):

- **Layer 0 — managed backups.** `.do/app.yaml` sets the database to
  `production: true`, so DigitalOcean takes automated **daily backups** with
  **7-day point-in-time recovery**. This is the fast path for "oops, I deleted a
  row" or a bad migration.
- **Layer 1 — independent encrypted dumps** (this service). A `backup` worker
  runs daily, exports `subscribers` + `issues` to JSON, encrypts it with a
  public key (the service can encrypt but **never decrypt** its own backups), and
  uploads it to DigitalOcean Spaces. This survives account compromise, an
  accidental cluster deletion, or leaving DO entirely.

### One-time setup

1. Generate a keypair (do this locally; keep the private key offline):
   ```bash
   python -m app.backup keygen
   ```
2. Create a **Spaces bucket** and a **Spaces access key** in DigitalOcean.
3. In the DO dashboard, set on the **backup worker**: `BACKUP_PUBLIC_KEY`
   (the public key), `SPACES_BUCKET`, `SPACES_REGION`, and the secrets
   `SPACES_KEY` / `SPACES_SECRET`.
4. **Retention:** add a Spaces **lifecycle rule** to expire objects under
   `newsletter-backups/` after e.g. 30 days — old encrypted PII should age out.

Take an ad-hoc backup any time with `python -m app.backup run`.

### Restoring

```bash
# 1. Download the encrypted object from Spaces, then decrypt with your OFFLINE key:
python -m app.backup decrypt --in newsletter-YYYYMMDD.json.nacl --out dump.json --key <base64-private-key>

# 2. Load it into a database (schema first via `alembic upgrade head`):
DATABASE_URL=... python -m app.backup restore --in dump.json
```

`restore` is idempotent for subscribers (matched by email), so it's safe to run
against a partially-populated database. **Test a restore once after setup** — an
untested backup isn't a backup.

## Environment variables

See `.env.example` for the complete list with descriptions.
