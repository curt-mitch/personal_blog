"""Privacy-preserving access logging.

Replaces the client IP in access logs with a keyed HMAC token, so logs never
contain raw IP addresses. The real IP is still used in-memory for rate limiting
(slowapi's get_remote_address) — it just never gets written down.

The token is stable for a given IP + secret, so you can still correlate requests
from one source (abuse/rate analysis) and, given a *candidate* IP, recompute the
hash to confirm a match — without holding a browsable list of everyone's IPs.
Only the request path is logged (never the query string), so signed confirm /
unsubscribe tokens don't leak into logs either.
"""

import hmac
import time
from hashlib import sha256

from starlette.requests import Request

from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger("newsletter.access")


def hash_ip(ip: str, secret: str) -> str:
    """Keyed, truncated HMAC of an IP — pseudonymous, not reversible."""
    return hmac.new(secret.encode(), f"access-ip:{ip}".encode(), sha256).hexdigest()[:12]


async def access_log_middleware(request: Request, call_next):
    start = time.perf_counter()
    client = request.client.host if request.client else "-"
    token = hash_ip(client, get_settings().secret_key)
    try:
        response = await call_next(request)
    except Exception:
        elapsed = (time.perf_counter() - start) * 1000
        logger.info("ip=%s %s %s -> 500 %.1fms", token, request.method, request.url.path, elapsed)
        raise
    elapsed = (time.perf_counter() - start) * 1000
    logger.info(
        "ip=%s %s %s -> %s %.1fms",
        token, request.method, request.url.path, response.status_code, elapsed,
    )
    return response
