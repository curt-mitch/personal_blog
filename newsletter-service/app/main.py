import base64
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, FastAPI, Form, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import EmailStr, TypeAdapter, ValidationError
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy.ext.asyncio import AsyncSession

from app import crud
from app.access_log import access_log_middleware
from app.alerts import notify_admin
from app.config import Settings, get_settings
from app.db import get_session
from app.emails import confirmation_email
from app.logging_config import configure_logging, get_logger
from app.models import SubscriberStatus
from app.postmark import PostmarkError, send_transactional
from app.templating import render
from app.tokens import (
    PURPOSE_CONFIRM,
    PURPOSE_UNSUBSCRIBE,
    TokenError,
    make_token,
    read_token,
)

configure_logging()
logger = get_logger("newsletter")

# Message shown to the user for any server-side failure (not validation errors).
SYSTEM_ERROR_MESSAGE = (
    "Something went wrong on our end. The site administrator has been notified — "
    "please try again later."
)

# Config the web service must have to run safely. Validated at startup so a
# misconfigured deploy fails fast instead of, e.g., signing tokens with an empty
# key. (DATABASE_URL is enforced separately by the Settings schema.)
_WEB_REQUIRED = (
    "secret_key",
    "webhook_secret",
    "postmark_server_token",
    "from_email",
    "site_url",
    "public_base_url",
)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    get_settings().require(*_WEB_REQUIRED)
    yield


limiter = Limiter(key_func=get_remote_address)
app = FastAPI(title="Newsletter Service", docs_url=None, redoc_url=None, lifespan=_lifespan)
app.state.limiter = limiter

_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
# Privacy-preserving access log (hashed client IP, path only). The default
# uvicorn access log (raw IP + full request line) is disabled in entrypoint.sh.
app.middleware("http")(access_log_middleware)

_email_adapter = TypeAdapter(EmailStr)


@app.exception_handler(RateLimitExceeded)
async def _rate_limit_handler(request: Request, exc: RateLimitExceeded) -> Response:
    return JSONResponse({"error": "Too many requests. Please try again shortly."}, status_code=429)


def _valid_email(raw: str) -> str | None:
    try:
        return _email_adapter.validate_python(raw.strip()).lower()
    except (ValidationError, ValueError):
        return None


def _wants_json(accept: str | None) -> bool:
    return bool(accept and "application/json" in accept)


def _within_resend_cooldown(sub, settings: Settings) -> bool:
    """True if a confirmation was sent to this address within the cooldown window."""
    last = sub.confirmation_sent_at
    if last is None:
        return False
    # SQLite returns naive datetimes; treat any naive value as UTC.
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    window = timedelta(seconds=settings.confirmation_resend_cooldown_seconds)
    return datetime.now(timezone.utc) - last < window


# --------------------------------------------------------------------------- #
# Health + embeddable form
# --------------------------------------------------------------------------- #
@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/embed", response_class=HTMLResponse)
async def embed(settings: Settings = Depends(get_settings)) -> HTMLResponse:
    """Canonical HTMX signup partial — the portable artifact for any front end."""
    return HTMLResponse(render("signup_form.html", action=f"{settings.public_base_url}/subscribe"))


# --------------------------------------------------------------------------- #
# Subscribe (double opt-in step 1)
# --------------------------------------------------------------------------- #
@app.post("/subscribe")
@limiter.limit("5/minute")
async def subscribe(
    request: Request,
    email: str = Form(default=""),
    website: str = Form(default=""),  # honeypot: real users leave this blank
    accept: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    json_mode = _wants_json(accept)

    # Support JSON clients (the Next.js fetch component) in addition to form posts.
    raw_email = email
    honeypot = website
    if not raw_email and request.headers.get("content-type", "").startswith("application/json"):
        body: dict[str, Any] = await request.json()
        raw_email = str(body.get("email", ""))
        honeypot = str(body.get("website", ""))

    # Silently accept honeypot hits so bots get no signal.
    if honeypot.strip():
        return _subscribe_ok(json_mode)

    valid = _valid_email(raw_email)
    if not valid:
        msg = "Please enter a valid email address."
        if json_mode:
            return JSONResponse({"error": msg}, status_code=400)
        return HTMLResponse(render("signup_error.html", message=msg), status_code=400)

    try:
        sub = await crud.upsert_pending(session, valid, source="website")

        # Send a confirmation only for pending addresses, and not if we already
        # sent one recently (anti-bombing cooldown). Already-confirmed addresses
        # never get another email. The response is identical eitherway, so no
        # signal leaks about whether/when a confirmation was sent.
        if sub.status == SubscriberStatus.pending.value and not _within_resend_cooldown(sub, settings):
            token = make_token(valid, PURPOSE_CONFIRM)
            confirm_url = f"{settings.public_base_url}/confirm?token={token}"
            subject, html_body, text_body = confirmation_email(
                confirm_url=confirm_url, settings=settings
            )
            await send_transactional(
                to=valid, subject=subject, html_body=html_body, text_body=text_body, settings=settings
            )
            sub.confirmation_sent_at = datetime.now(timezone.utc)
    except PostmarkError as exc:
        # Postmark is the failing dependency, so don't try to alert through it —
        # the durable error log is the record of record.
        return await _handle_system_error(
            session=session, json_mode=json_mode, context="subscribe:postmark",
            email=valid, exc=exc, settings=settings, notify=False,
        )
    except Exception as exc:  # noqa: BLE001 — any unexpected failure is handled gracefully
        return await _handle_system_error(
            session=session, json_mode=json_mode, context="subscribe",
            email=valid, exc=exc, settings=settings, notify=True,
        )

    return _subscribe_ok(json_mode)


async def _handle_system_error(
    *,
    session: AsyncSession,
    json_mode: bool,
    context: str,
    email: str | None,
    exc: Exception,
    settings: Settings,
    notify: bool,
) -> Response:
    """Log a server-side failure durably and return a friendly response.

    Rolls back the (possibly half-applied) request transaction, records the error
    to stdout and the error_events table, and optionally emails the admin.
    """
    logger.exception("[%s] %s for %s", context, type(exc).__name__, email or "-")
    try:
        await session.rollback()
        await crud.log_error(
            session, context=context, error_type=type(exc).__name__, detail=str(exc), email=email
        )
    except Exception:  # noqa: BLE001 — persisting the error must never mask it
        logger.exception("failed to persist error_event for context=%s", context)

    if notify:
        try:
            await notify_admin(context=context, email=email, exc=exc, settings=settings)
        except Exception:  # noqa: BLE001
            logger.exception("admin notification failed for context=%s", context)

    if json_mode:
        return JSONResponse({"error": SYSTEM_ERROR_MESSAGE}, status_code=503)
    return HTMLResponse(render("signup_error.html", message=SYSTEM_ERROR_MESSAGE), status_code=503)


def _subscribe_ok(json_mode: bool) -> Response:
    if json_mode:
        return JSONResponse(
            {"ok": True, "message": "Check your inbox to confirm your subscription."},
            status_code=201,
        )
    return HTMLResponse(render("signup_success.html"), status_code=201)


# --------------------------------------------------------------------------- #
# Confirm (double opt-in step 2)
# --------------------------------------------------------------------------- #
@app.get("/confirm", response_class=HTMLResponse)
async def confirm(
    token: str,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    try:
        email = read_token(token, PURPOSE_CONFIRM, max_age=settings.confirm_token_max_age_seconds)
    except TokenError:
        return HTMLResponse(
            render(
                "message.html",
                title="Link expired or invalid",
                body="This confirmation link is no longer valid. Please subscribe again.",
                settings=settings,
            ),
            status_code=400,
        )

    sub = await crud.confirm(session, email)
    if sub is None:
        return HTMLResponse(
            render(
                "message.html",
                title="Subscription not found",
                body="We couldn't find that subscription. Please subscribe again.",
                settings=settings,
            ),
            status_code=404,
        )
    return HTMLResponse(
        render(
            "message.html",
            title="You're subscribed! 🎉",
            body=(
                f"Thanks for confirming. You'll now receive {settings.site_name} in your inbox. "
                "We don't track opens or clicks, and every email has a one-click unsubscribe link."
            ),
            settings=settings,
        )
    )


# --------------------------------------------------------------------------- #
# Unsubscribe (GET for humans, POST for RFC 8058 one-click)
# --------------------------------------------------------------------------- #
async def _do_unsubscribe(token: str, session: AsyncSession, settings: Settings) -> tuple[bool, str]:
    try:
        email = read_token(token, PURPOSE_UNSUBSCRIBE)
    except TokenError:
        return False, "This unsubscribe link is invalid."
    await crud.delete_by_email(session, email)
    return True, (
        f"You've been unsubscribed from {settings.site_name} and your email has been "
        "permanently deleted from our list. Sorry to see you go!"
    )


@app.get("/unsubscribe", response_class=HTMLResponse)
async def unsubscribe_get(
    token: str,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    ok, msg = await _do_unsubscribe(token, session, settings)
    return HTMLResponse(
        render(
            "message.html",
            title="Unsubscribed" if ok else "Invalid link",
            body=msg,
            settings=settings,
        ),
        status_code=200 if ok else 400,
    )


@app.post("/unsubscribe")
async def unsubscribe_post(
    token: str = "",
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    ok, _ = await _do_unsubscribe(token, session, settings)
    return Response(status_code=200 if ok else 400)


# --------------------------------------------------------------------------- #
# Postmark webhooks (suppression sync)
# --------------------------------------------------------------------------- #
def _webhook_authorized(authorization: str | None, settings: Settings) -> bool:
    if not authorization or not authorization.lower().startswith("basic "):
        return False
    try:
        decoded = base64.b64decode(authorization.split(" ", 1)[1]).decode()
    except Exception:
        return False
    _, _, password = decoded.partition(":")
    return secrets.compare_digest(password, settings.webhook_secret)


@app.post("/webhooks/postmark")
async def postmark_webhook(
    request: Request,
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    if not _webhook_authorized(authorization, settings):
        return JSONResponse({"error": "unauthorized"}, status_code=401)

    payload = await request.json()
    record_type = payload.get("RecordType", "")
    email = (payload.get("Email") or payload.get("Recipient") or "").strip()
    if not email:
        return Response(status_code=204)

    # Any suppression signal (unsubscribe, hard bounce, spam complaint) removes
    # the address entirely — we keep no record, per the privacy statement.
    if record_type in ("Bounce", "SpamComplaint"):
        await crud.delete_by_email(session, email)
    elif record_type == "SubscriptionChange" and payload.get("SuppressSending"):
        await crud.delete_by_email(session, email)
    return Response(status_code=204)
