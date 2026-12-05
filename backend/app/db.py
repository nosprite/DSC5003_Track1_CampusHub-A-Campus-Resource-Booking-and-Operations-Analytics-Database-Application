from collections.abc import Generator
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from .config import settings
from .models import Base

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=15,
    max_overflow=30,
    connect_args={"options": "-c timezone=UTC"},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as db:
        try:
            yield db
        finally:
            db.rollback()


def init_db() -> None:
    """Transaction-scoped initial schema migration, safe under concurrent startup."""
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(72641830)"))
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist"))
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        connection.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
            )
        )
        Base.metadata.create_all(connection)
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_resource_text_trgm ON resources USING gin ((name || ' ' || location || ' ' || description) gin_trgm_ops)"
            )
        )
        connection.execute(
            text("INSERT INTO schema_migrations(version) VALUES (1) ON CONFLICT DO NOTHING")
        )
