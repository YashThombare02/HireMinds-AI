"""
Minimal SMTP sender (Lane Y).

Email is a best-effort extra on top of in-app notifications, so nothing here
may raise: a down or slow mail server must never fail a request or a pipeline
transition.
"""
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger(__name__)


def smtp_configured() -> bool:
    return bool(settings.SMTP_HOST and settings.SMTP_FROM)


def send_email(to_address: str, subject: str, body: str) -> bool:
    """Send one plain-text email. Returns True on success, False otherwise."""
    if not smtp_configured() or not to_address:
        return False
    message = EmailMessage()
    message["From"] = settings.SMTP_FROM
    message["To"] = to_address
    message["Subject"] = subject
    message.set_content(body)
    try:
        # The timeout covers connect and every blocking socket operation.
        with smtplib.SMTP(
            settings.SMTP_HOST, settings.SMTP_PORT, timeout=settings.SMTP_TIMEOUT_SECONDS
        ) as server:
            if settings.SMTP_USE_TLS:
                server.starttls()
            if settings.SMTP_USER:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(message)
        return True
    except Exception as exc:  # noqa: BLE001 - any failure must stay non-fatal
        # Log the exception type only: messages can echo addresses (personal data).
        logger.warning("Email delivery failed: %s", type(exc).__name__)
        return False
