import os

# Configure environment BEFORE importing app modules (settings read at import).
os.environ.setdefault("SECRET_KEY", "test-secret-key-please-ignore")
os.environ.setdefault("WEBHOOK_SECRET", "test-webhook-secret")
os.environ.setdefault("PUBLIC_BASE_URL", "http://testserver")
os.environ.setdefault("POSTMARK_SERVER_TOKEN", "POSTMARK_API_TEST")
os.environ.setdefault("FROM_EMAIL", "newsletter@example.com")
os.environ.setdefault("SITE_URL", "https://example.com")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app import main  # noqa: E402
from app.db import Base, get_session  # noqa: E402


@pytest_asyncio.fixture
async def session_factory():
    # A single shared in-memory DB for the test via a static connection pool.
    from sqlalchemy.pool import StaticPool

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest_asyncio.fixture
async def client(session_factory):
    async def _override_get_session():
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    main.app.dependency_overrides[get_session] = _override_get_session
    main.limiter.enabled = False  # don't rate-limit tests

    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac

    main.app.dependency_overrides.clear()


@pytest.fixture
def sent_emails(monkeypatch):
    """Capture confirmation emails instead of hitting Postmark."""
    captured = []

    async def _fake_send_transactional(*, to, subject, html_body, text_body, settings=None):
        captured.append({"to": to, "subject": subject, "html": html_body, "text": text_body})
        return {"MessageID": "test", "ErrorCode": 0}

    monkeypatch.setattr(main, "send_transactional", _fake_send_transactional)
    return captured


@pytest.fixture
def failing_postmark(monkeypatch):
    """Make Postmark confirmation sends fail, to exercise error handling."""
    from app.postmark import PostmarkError

    async def _boom(**kwargs):
        raise PostmarkError("Postmark 500: service unavailable")

    monkeypatch.setattr(main, "send_transactional", _boom)
