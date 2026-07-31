from app.config import Settings


def test_do_managed_pg_url_strips_sslmode_and_sets_ssl_arg():
    # DigitalOcean managed Postgres injects ?sslmode=require
    s = Settings(database_url="postgresql://u:p@db-host:25060/newsletter?sslmode=require")
    assert s.sqlalchemy_url == "postgresql+asyncpg://u:p@db-host:25060/newsletter"
    assert s.db_connect_args == {"ssl": "require"}


def test_plain_local_postgres_needs_no_ssl():
    s = Settings(database_url="postgresql://u:p@localhost:5432/newsletter")
    assert s.sqlalchemy_url == "postgresql+asyncpg://u:p@localhost:5432/newsletter"
    assert s.db_connect_args == {}


def test_sqlite_is_untouched():
    s = Settings(database_url="sqlite+aiosqlite:///:memory:")
    assert s.sqlalchemy_url == "sqlite+aiosqlite:///:memory:"
    assert s.db_connect_args == {}


def test_error_detail_redacts_credentials_and_caps_length():
    from app.crud import _sanitize_detail

    dsn = "connection failed: postgresql://admin:s3cr3t@db-host:25060/newsletter?sslmode=require"
    out = _sanitize_detail(dsn)
    assert "s3cr3t" not in out
    assert "***:***@db-host" in out
    assert len(_sanitize_detail("x" * 5000)) == 500
