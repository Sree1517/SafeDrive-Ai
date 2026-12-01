"""Tests for EmailService (SIMULATED SMTP)."""

from datetime import datetime
from unittest.mock import MagicMock, patch

from app.services.email_service import EmailService
from app.core.config import settings


def test_not_configured_returns_status(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", None)
    monkeypatch.setattr(settings, "SMTP_USER", None)
    monkeypatch.setattr(settings, "SMTP_PASSWORD", None)
    monkeypatch.setattr(settings, "SMTP_FROM", None)

    svc = EmailService()
    assert svc.is_configured is False
    assert svc.status == "NOT_CONFIGURED"
    ok, msg = svc.send_emergency_email(
        "Alice", 1, "SEVERE_DROWSINESS", 0.95, datetime.utcnow(), [{"email": "a@b.com"}]
    )
    assert ok is False
    assert "NOT CONFIGURED" in msg


def test_simulated_send_multiple_recipients_and_duplicate_prevention(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USER", "user@example.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "secret")
    monkeypatch.setattr(settings, "SMTP_FROM", "user@example.com")

    mock_smtp_instance = MagicMock()
    mock_smtp_cls = MagicMock()
    mock_smtp_cls.return_value.__enter__.return_value = mock_smtp_instance

    with patch("app.services.email_service.smtplib.SMTP", mock_smtp_cls):
        svc = EmailService()
        assert svc.is_configured is True

        contacts = [
            {"name": "Contact 1", "email": "c1@example.com"},
            {"name": "Contact 2", "email": "c2@example.com"},
        ]
        ok, msg = svc.send_emergency_email(
            "Alice", 42, "SEVERE_DROWSINESS", 0.96, datetime.utcnow(), contacts, "OFF"
        )
        assert ok is True
        assert "2 recipient" in msg
        assert mock_smtp_instance.sendmail.call_count == 1

        # Duplicate for same incident_id must NOT send another email
        ok2, msg2 = svc.send_emergency_email(
            "Alice", 42, "SEVERE_DROWSINESS", 0.96, datetime.utcnow(), contacts, "OFF"
        )
        assert ok2 is True
        assert msg2 == "Already sent"
        assert mock_smtp_instance.sendmail.call_count == 1
