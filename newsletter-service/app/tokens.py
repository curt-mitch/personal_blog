"""Stateless, signed tokens for the double opt-in and unsubscribe links.

Tokens carry the subscriber email and a purpose so a confirm token cannot be
replayed as an unsubscribe token (or vice versa). No token column is needed.
"""

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import get_settings

PURPOSE_CONFIRM = "confirm"
PURPOSE_UNSUBSCRIBE = "unsubscribe"

_SALT = "newsletter-tokens-v1"


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt=_SALT)


def make_token(email: str, purpose: str) -> str:
    return _serializer().dumps({"email": email.lower(), "purpose": purpose})


class TokenError(Exception):
    """Raised when a token is invalid, tampered with, or expired."""


def read_token(token: str, purpose: str, max_age: int | None = None) -> str:
    """Return the email encoded in ``token`` if valid for ``purpose``.

    ``max_age`` (seconds) is enforced only when provided — confirm tokens
    expire, unsubscribe tokens do not.
    """
    try:
        data = _serializer().loads(token, max_age=max_age)
    except SignatureExpired as exc:
        raise TokenError("Token has expired") from exc
    except BadSignature as exc:
        raise TokenError("Invalid token") from exc

    if not isinstance(data, dict) or data.get("purpose") != purpose:
        raise TokenError("Token purpose mismatch")
    email = data.get("email")
    if not email:
        raise TokenError("Token missing email")
    return email
