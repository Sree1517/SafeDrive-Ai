"""Emergency email notification service.

Sends email alerts to registered emergency contacts when
SEVERE_DROWSINESS incidents occur.  Uses SMTP via smtplib.
"""

import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from typing import List, Tuple, Optional, Set

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmailService:
    """Manages emergency email notifications."""

    def __init__(self):
        self._sent_incident_ids: Set[int] = set()
        self._status: str = "NOT_CONFIGURED"
        self._last_error: Optional[str] = None
        self._last_attempt: Optional[dict] = None
        self._check_configuration()

    def _check_configuration(self):
        """Check if SMTP credentials are available."""
        if (
            settings.SMTP_HOST
            and settings.SMTP_USER
            and settings.SMTP_PASSWORD
            and settings.SMTP_FROM
        ):
            self._status = "CONFIGURED"
        else:
            self._status = "NOT_CONFIGURED"
            logger.warning("Email service not configured – SMTP credentials missing")

    def _record_attempt(self, status_label: str, message: str, success: bool):
        self._last_attempt = {
            "timestamp": datetime.utcnow().isoformat(),
            "status": status_label,
            "message": message,
            "success": success,
        }

    @property
    def last_attempt(self) -> Optional[dict]:
        return self._last_attempt

    @property
    def display_status(self) -> str:
        if self._last_attempt:
            return self._last_attempt["status"]
        if self._status == "NOT_CONFIGURED":
            return "EMAIL NOT CONFIGURED"
        if self._status == "ERROR":
            return "CONFIGURATION ERROR"
        return "CONFIGURED"

    def configure(
        self,
        smtp_host: str,
        smtp_port: int,
        smtp_user: str,
        smtp_password: str,
        smtp_from: Optional[str] = None,
    ):
        """Update SMTP settings at runtime and re-evaluate configuration."""
        settings.SMTP_HOST = smtp_host.strip()
        settings.SMTP_PORT = int(smtp_port)
        settings.SMTP_USER = smtp_user.strip()
        settings.SMTP_PASSWORD = smtp_password
        settings.SMTP_FROM = (smtp_from or smtp_user).strip()
        self._last_error = None
        self._check_configuration()

    @property
    def is_configured(self) -> bool:
        return self._status == "CONFIGURED"

    @property
    def status(self) -> str:
        return self._status

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    def send_emergency_email(
        self,
        driver_name: str,
        incident_id: int,
        predicted_state: str,
        confidence: float,
        timestamp: datetime,
        contacts: List[dict],
        motor_status: str = "OFF",
    ) -> Tuple[bool, str]:
        """Send an emergency email to all contacts for a severe incident.

        Returns (success: bool, message: str).
        """
        if not self.is_configured:
            return False, "EMAIL NOT CONFIGURED"

        # Prevent duplicate emails per (incident_id, predicted_state), while allowing escalation
        dedup_key = (incident_id, predicted_state) if incident_id is not None else None
        if dedup_key is not None and dedup_key in self._sent_incident_ids:
            logger.info("Email already sent for incident %d (%s) – skipping", incident_id, predicted_state)
            return True, "Already sent"

        recipients = [c.get("email") for c in contacts if c.get("email")]
        if not recipients:
            return False, "No emergency contacts with email addresses"

        severity_label = "EMERGENCY ALERT" if predicted_state == "SEVERE_DROWSINESS" else "RISK ALERT"
        subject = f"🚨 {severity_label} – {driver_name} – {predicted_state.replace('_', ' ').title()}"

        body = self._build_email_body(
            driver_name, predicted_state, confidence, timestamp, motor_status
        )

        try:
            sender_addr = settings.SMTP_FROM if "@" in (settings.SMTP_FROM or "") else settings.SMTP_USER
            smtp_pass = (settings.SMTP_PASSWORD or "").replace(" ", "")
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{settings.SMTP_FROM} <{sender_addr}>" if settings.SMTP_FROM and "@" not in settings.SMTP_FROM else sender_addr
            msg["To"] = ", ".join(recipients)

            text_part = MIMEText(body["text"], "plain")
            html_part = MIMEText(body["html"], "html")
            msg.attach(text_part)
            msg.attach(html_part)

            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
                server.ehlo()
                if settings.SMTP_PORT != 25:
                    server.starttls()
                    server.ehlo()
                server.login(settings.SMTP_USER, smtp_pass)
                server.sendmail(sender_addr, recipients, msg.as_string())

            if dedup_key is not None:
                self._sent_incident_ids.add(dedup_key)
            self._status = "CONFIGURED"
            self._last_error = None
            msg_ok = f"NOTIFICATION SENT (accepted by SMTP for {len(recipients)} recipient(s))"
            self._record_attempt("NOTIFICATION SENT", msg_ok, True)
            logger.info(
                "Emergency email sent for incident %d to %s",
                incident_id,
                recipients,
            )
            return True, msg_ok

        except smtplib.SMTPAuthenticationError as exc:
            self._last_error = f"SMTP authentication failed: {exc}"
            self._status = "ERROR"
            self._record_attempt("CONFIGURATION ERROR", self._last_error, False)
            logger.error(self._last_error)
            return False, self._last_error

        except smtplib.SMTPException as exc:
            self._last_error = f"SMTP error: {exc}"
            self._status = "ERROR"
            self._record_attempt("EMAIL SEND FAILED", self._last_error, False)
            logger.error(self._last_error)
            return False, self._last_error

        except Exception as exc:
            self._last_error = f"Email error: {exc}"
            self._status = "ERROR"
            self._record_attempt("EMAIL SEND FAILED", self._last_error, False)
            logger.error(self._last_error)
            return False, self._last_error

    def send_test_email(self, recipient: str) -> Tuple[bool, str]:
        """Send a test email to verify SMTP configuration."""
        if not self.is_configured:
            self._record_attempt("EMAIL NOT CONFIGURED", "EMAIL NOT CONFIGURED", False)
            return False, "EMAIL NOT CONFIGURED"

        try:
            sender_addr = settings.SMTP_FROM if "@" in (settings.SMTP_FROM or "") else settings.SMTP_USER
            smtp_pass = (settings.SMTP_PASSWORD or "").replace(" ", "")
            msg = MIMEText(
                "This is a test email from SafeDrive AI Driver Monitoring System.\n"
                "The SMTP server accepted this test message.",
                "plain",
            )
            msg["Subject"] = "SafeDrive AI – Email Configuration Test"
            msg["From"] = f"{settings.SMTP_FROM} <{sender_addr}>" if settings.SMTP_FROM and "@" not in settings.SMTP_FROM else sender_addr
            msg["To"] = recipient

            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
                server.ehlo()
                if settings.SMTP_PORT != 25:
                    server.starttls()
                    server.ehlo()
                server.login(settings.SMTP_USER, smtp_pass)
                server.sendmail(sender_addr, [recipient], msg.as_string())

            self._status = "CONFIGURED"
            self._last_error = None
            self._record_attempt("TEST EMAIL SENT", f"TEST EMAIL SENT (SMTP accepted for {recipient})", True)
            return True, f"TEST EMAIL SENT (SMTP accepted for {recipient})"

        except smtplib.SMTPAuthenticationError as exc:
            self._last_error = f"SMTP authentication failed: {exc}"
            self._status = "ERROR"
            self._record_attempt("CONFIGURATION ERROR", self._last_error, False)
            return False, self._last_error

        except Exception as exc:
            self._last_error = str(exc)
            self._status = "ERROR"
            self._record_attempt("EMAIL SEND FAILED", f"EMAIL SEND FAILED: {exc}", False)
            return False, f"EMAIL SEND FAILED: {exc}"

    def _build_email_body(
        self,
        driver_name: str,
        predicted_state: str,
        confidence: float,
        timestamp: datetime,
        motor_status: str,
    ) -> dict:
        """Build plain text and HTML email body."""
        time_str = timestamp.strftime("%Y-%m-%d %H:%M:%S")
        confidence_pct = f"{confidence * 100:.1f}%" if confidence else "N/A"

        text = (
            f"EMERGENCY ALERT – DRIVER DROWSINESS DETECTED\n"
            f"{'=' * 50}\n\n"
            f"Driver: {driver_name}\n"
            f"Date/Time: {time_str}\n"
            f"Detected Condition: {predicted_state}\n"
            f"AI Confidence: {confidence_pct}\n"
            f"Vehicle Motor/Relay: {motor_status}\n\n"
            f"The SafeDrive AI monitoring system has detected severe drowsiness "
            f"indicators for driver {driver_name}.\n\n"
            f"PLEASE CHECK ON THE DRIVER IMMEDIATELY.\n\n"
            f"This is an automated alert from the SafeDrive AI Driver Monitoring System.\n"
            f"This system is an academic prototype and should not be relied upon "
            f"as the sole safety mechanism.\n"
        )

        html = f"""
        <html><body style="font-family: Arial, sans-serif; max-width: 600px;">
        <div style="background: #d32f2f; color: white; padding: 20px; border-radius: 8px 8px 0 0;">
            <h1 style="margin:0;">🚨 EMERGENCY ALERT</h1>
            <p style="margin:5px 0 0 0;">Driver Drowsiness Detected</p>
        </div>
        <div style="padding: 20px; border: 1px solid #ddd; border-top: none;">
            <table style="width:100%; border-collapse: collapse;">
                <tr><td style="padding:8px; font-weight:bold;">Driver:</td><td style="padding:8px;">{driver_name}</td></tr>
                <tr><td style="padding:8px; font-weight:bold;">Date/Time:</td><td style="padding:8px;">{time_str}</td></tr>
                <tr><td style="padding:8px; font-weight:bold;">Condition:</td><td style="padding:8px; color:#d32f2f; font-weight:bold;">{predicted_state}</td></tr>
                <tr><td style="padding:8px; font-weight:bold;">AI Confidence:</td><td style="padding:8px;">{confidence_pct}</td></tr>
                <tr><td style="padding:8px; font-weight:bold;">Motor/Relay:</td><td style="padding:8px;">{motor_status}</td></tr>
            </table>
            <div style="background: #fff3e0; padding: 15px; margin-top: 15px; border-radius: 4px; border-left: 4px solid #ff9800;">
                <strong>⚠️ PLEASE CHECK ON THE DRIVER IMMEDIATELY</strong>
            </div>
            <p style="color: #777; font-size: 12px; margin-top: 20px;">
                This is an automated alert from SafeDrive AI Driver Monitoring System.
                This system is an academic prototype.
            </p>
        </div>
        </body></html>
        """

        return {"text": text, "html": html}

    def get_status_dict(self) -> dict:
        return {
            "status": self._status,
            "configured": self.is_configured,
            "last_error": self._last_error,
            "smtp_host": settings.SMTP_HOST or "Not set",
            "smtp_port": settings.SMTP_PORT,
        }
