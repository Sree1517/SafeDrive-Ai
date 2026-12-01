"""Database engine, session factory, and dependency injection."""

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session
from typing import Generator

from app.core.config import settings
from app.core.logging_config import get_logger
from app.database.models import Base

logger = get_logger(__name__)

engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {},
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """Create all tables and apply lightweight SQLite column migrations."""
    logger.info("Initialising database tables …")
    Base.metadata.create_all(bind=engine)

    if "sqlite" in settings.DATABASE_URL:
        migrations = {
            "incidents": {
                "initial_state": "VARCHAR(50)",
                "highest_state": "VARCHAR(50)",
                "status": "VARCHAR(30) DEFAULT 'ACTIVE'",
                "recovery_timestamp": "DATETIME",
                "duration_seconds": "FLOAT",
                "behaviour_summary": "TEXT",
            },
            "monitoring_logs": {
                "session_id": "VARCHAR(64)",
                "behaviour_summary": "TEXT",
                "camera_status": "VARCHAR(50)",
                "model_status": "VARCHAR(50)",
            },
        }
        with engine.begin() as conn:
            for table, cols in migrations.items():
                existing = {
                    row[1]
                    for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
                }
                for col, col_type in cols.items():
                    if col not in existing:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
                        logger.info("Migrated %s: added column %s", table, col)

    logger.info("Database tables ready.")


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a DB session and closes it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
