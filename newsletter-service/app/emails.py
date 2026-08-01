"""Build outbound email bodies (confirmation + issue) from templates."""

from app.config import Settings
from app.templating import render


def confirmation_email(*, confirm_url: str, settings: Settings) -> tuple[str, str, str]:
    """Return (subject, html_body, text_body) for the double opt-in email."""
    subject = f"Please confirm your subscription to {settings.site_name}"
    ctx = {
        "confirm_url": confirm_url,
        "site_name": settings.site_name,
        "site_url": settings.site_url,
        "privacy_url": f"{settings.site_url}/privacy",
    }
    html_body = render("email/confirm.html", **ctx)
    text_body = render("email/confirm.txt", **ctx)
    return subject, html_body, text_body


def issue_email(
    *,
    subject: str,
    content_html: str,
    content_text: str,
    unsubscribe_url: str,
    settings: Settings,
) -> tuple[str, str]:
    """Return (html_body, text_body) for one rendered newsletter issue.

    ``content_text`` is the original markdown source, used verbatim as a readable
    plain-text alternative.
    """
    ctx = {
        "subject": subject,
        "content_html": content_html,
        "content_text": content_text,
        "unsubscribe_url": unsubscribe_url,
        "site_name": settings.site_name,
        "site_url": settings.site_url,
        "privacy_url": f"{settings.site_url}/privacy",
    }
    html_body = render("email/issue.html", **ctx)
    text_body = render("email/issue.txt", **ctx)
    return html_body, text_body
