"""Deliver login and recovery codes without writing credentials to logs."""

import smtplib
import ssl
from email.message import EmailMessage

from .config import settings
from .deps import err


def send_code(address: str | None, code: str, purpose: str) -> None:
    if not address:
        raise err(503, "MAIL_UNAVAILABLE", "Delivery unavailable.")
    if settings.dev_mode:
        return
    try:
        msg = EmailMessage()
        msg["Subject"] = "Hostel attendance verification"
        msg["From"], msg["To"] = settings.smtp_from, address
        msg.set_content(
            f"{purpose}\nCode: {code}\nExpires in {settings.otp_ttl_seconds} seconds. "
            "Never share this code. If unexpected, contact hostel administration."
        )
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
    except (OSError, ValueError, smtplib.SMTPException):
        raise err(503, "MAIL_UNAVAILABLE", "Delivery unavailable.") from None
