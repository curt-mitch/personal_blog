"""Best-effort admin notification for system errors.

Sends a short alert email via Postmark when ADMIN_EMAIL is configured. This is
strictly best-effort: it never raises, and callers skip it when Postmark itself
is the failing dependency (its own log record still captures the error).
"""

from app.config import Settings
from app.logging_config import get_logger
from app.postmark import send_transactional

logger = get_logger(__name__)


async def notify_admin(*, context: str, email: str | None, exc: Exception, settings: Settings) -> None:
    if not settings.admin_email:
        return
    subject = f"[{settings.site_name}] newsletter error in {context}"
    body = (
        f"Context: {context}\n"
        f"Subscriber email: {email or '-'}\n"
        f"Error: {type(exc).__name__}: {exc}\n"
    )
    html = (
        f"<p><strong>Context:</strong> {context}</p>"
        f"<p><strong>Subscriber email:</strong> {email or '-'}</p>"
        f"<p><strong>Error:</strong> {type(exc).__name__}: {exc}</p>"
    )
    try:
        await send_transactional(
            to=settings.admin_email,
            subject=subject,
            html_body=html,
            text_body=body,
            settings=settings,
        )
    except Exception:
        logger.exception("failed to send admin alert email")
