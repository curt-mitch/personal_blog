from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# libpq-style params asyncpg does NOT accept as connect kwargs; handled via ssl arg.
_LIBPQ_SSL_KEYS = {"sslmode", "ssl", "channel_binding"}


class Settings(BaseSettings):
    """Application configuration, loaded from environment / .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    database_url: str = "postgresql+asyncpg://newsletter:newsletter@localhost:5432/newsletter"

    # Postmark
    postmark_server_token: str = "POSTMARK_API_TEST"
    postmark_transactional_stream: str = "outbound"
    postmark_broadcast_stream: str = "broadcast"
    from_email: str = "newsletter@curt-mitch.com"
    from_name: str = "A Marvelous Balance"
    reply_to_email: str | None = None
    # If set, system errors send a best-effort alert email here.
    admin_email: str | None = None

    # Security
    secret_key: str = "change-me"
    webhook_secret: str = "change-me-too"

    # URLs / CORS
    public_base_url: str = "http://localhost:8000"
    allowed_origins: str = "http://localhost:3000,https://curt-mitch.com"

    # Branding
    site_name: str = "A Marvelous Balance"
    site_url: str = "https://curt-mitch.com"

    # Backups (Layer 1: encrypted logical dumps to object storage)
    backup_public_key: str | None = None  # base64 NaCl X25519 public key (encrypt-only)
    backup_prefix: str = "newsletter-backups"
    backup_schedule: str = "03:00"  # UTC HH:MM for the scheduler worker
    spaces_bucket: str | None = None
    spaces_region: str | None = None
    spaces_endpoint: str | None = None  # defaults to https://<region>.digitaloceanspaces.com
    spaces_key: str | None = None
    spaces_secret: str | None = None

    confirm_token_max_age_hours: int = Field(default=72, ge=1)
    # Don't re-send a confirmation email to the same pending address within this
    # window — limits confirmation-email abuse / bombing.
    confirmation_resend_cooldown_seconds: int = Field(default=600, ge=0)

    def _driver_url(self) -> str:
        """Normalise a plain postgres URL (e.g. from DO) to the asyncpg driver."""
        url = self.database_url
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql://", 1)
        if url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url

    @property
    def sqlalchemy_url(self) -> str:
        """asyncpg URL with libpq-only params (e.g. sslmode) stripped — asyncpg
        takes SSL via connect_args instead (see db_connect_args)."""
        url = self._driver_url()
        parts = urlsplit(url)
        if not parts.scheme.startswith("postgresql"):
            return url  # e.g. sqlite:/// — leave untouched
        kept = [(k, v) for k, v in parse_qsl(parts.query) if k not in _LIBPQ_SSL_KEYS]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment))

    @property
    def db_connect_args(self) -> dict:
        """Translate a sslmode/ssl query param into asyncpg's ``ssl`` connect arg.

        DigitalOcean managed Postgres injects ``?sslmode=require``; asyncpg rejects
        ``sslmode`` as a kwarg but accepts the same values via ``ssl=``.
        """
        parts = urlsplit(self._driver_url())
        if not parts.scheme.startswith("postgresql"):
            return {}
        q = dict(parse_qsl(parts.query))
        mode = q.get("sslmode") or q.get("ssl")
        return {"ssl": mode} if mode else {}

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def confirm_token_max_age_seconds(self) -> int:
        return self.confirm_token_max_age_hours * 3600

    @property
    def spaces_endpoint_url(self) -> str | None:
        if self.spaces_endpoint:
            return self.spaces_endpoint
        if self.spaces_region:
            return f"https://{self.spaces_region}.digitaloceanspaces.com"
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
