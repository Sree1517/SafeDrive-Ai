"""Shared pytest fixtures for the Driver Monitoring System test suite."""

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Ensure backend/ is on sys.path so `import app...` works
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.models import Base  # noqa: E402
from app.database.database import get_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="function")
def db_session():
    """Create a fresh in-memory SQLite database session for each test."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def client(db_session):
    """FastAPI TestClient backed by the in-memory SQLite session."""
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def sample_features_safe():
    """Sample feature dictionary representative of an alert (SAFE) driver."""
    return {
        "left_ear": 0.32,
        "right_ear": 0.31,
        "avg_ear": 0.315,
        "mar": 0.24,
        "blink_rate": 12.0,
        "eye_closure_duration": 0.0,
        "perclos": 0.04,
        "head_pitch": 2.0,
        "head_yaw": 1.0,
        "head_roll": 0.5,
        "yawn_indicator": 0.0,
        "temporal_variation": 0.015,
    }


@pytest.fixture
def sample_features_severe():
    """Sample feature dictionary representative of SEVERE_DROWSINESS."""
    return {
        "left_ear": 0.12,
        "right_ear": 0.11,
        "avg_ear": 0.115,
        "mar": 0.68,
        "blink_rate": 5.0,
        "eye_closure_duration": 18.0,
        "perclos": 0.58,
        "head_pitch": 13.5,
        "head_yaw": 6.0,
        "head_roll": 3.5,
        "yawn_indicator": 1.0,
        "temporal_variation": 0.14,
    }


@pytest.fixture
def mock_serial_manager():
    """Simulated Arduino serial manager for hardware-independent tests."""
    mgr = MagicMock()
    mgr.is_connected = True
    mgr.status = "CONNECTED"
    mgr.send_command.return_value = "ACK:SAFE"
    return mgr
