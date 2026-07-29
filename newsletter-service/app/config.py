from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    confirm_token_max_age_hours: int = Field(default=72, ge=1)

    @property
    def sqlalchemy_url(self) -> str:
        """Normalise a plain postgres URL (e.g. from DO) to the asyncpg driver."""
        url = self.database_url
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql://", 1)
        if url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def confirm_token_max_age_seconds(self) -> int:
        return self.confirm_token_max_age_hours * 3600


@lru_cache
def get_settings() -> Settings:
    return Settings()
