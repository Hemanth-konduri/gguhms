"""Shared transport for verification codes and individual absence notices."""

import http.client
import json
import smtplib
import ssl
from email.message import EmailMessage

from .config import settings
from .deps import err


def send_code(address: str | None, code: str, purpose: str) -> None:
    if not address or settings.mail_provider == "disabled":
        raise err(503, "MAIL_UNAVAILABLE", "Delivery unavailable.")
    if settings.dev_mode:
        return
    try:
        deliver(
            address,
            "Hostel attendance verification",
            f"{purpose}\nCode: {code}\nExpires in {settings.otp_ttl_seconds} seconds. "
            "Never share this code. If unexpected, contact hostel administration.",
        )
    except (OSError, ValueError, http.client.HTTPException, smtplib.SMTPException):
        raise err(503, "MAIL_UNAVAILABLE", "Delivery unavailable.") from None


class Rejected(OSError):
    """The provider explicitly refused a submission."""


def deliver(address: str, subject: str, content: str):
    if settings.dev_mode or settings.mail_provider == "disabled":
        raise Rejected()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"], msg["To"] = settings.smtp_from, address
    msg.set_content(content)
    if settings.mail_provider == "brevo":
        conn = http.client.HTTPSConnection("api.brevo.com", timeout=10)
        try:
            data = {
                "sender": {"email": settings.smtp_from},
                "to": [{"email": address}],
                "subject": str(msg["Subject"]),
                "textContent": msg.get_content(),
            }
            conn.request(
                "POST",
                "/v3/smtp/email",
                json.dumps(data),
                {"api-key": settings.brevo_api_key, "Content-Type": "application/json"},
            )
            status = conn.getresponse().status
            if 400 <= status < 500 and status != 408:
                raise Rejected()
            if status != 201:
                raise OSError("Provider outcome unknown")
            return
        finally:
            conn.close()
    gmail = settings.mail_provider == "gmail"
    with smtplib.SMTP(
        "smtp.gmail.com" if gmail else settings.smtp_host,
        587 if gmail else settings.smtp_port,
        timeout=10,
    ) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user:
            smtp.login(
                settings.smtp_user,
                settings.smtp_password.replace(" ", "") if gmail else settings.smtp_password,
            )
        try:
            smtp.send_message(msg)
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError):
            raise Rejected() from None
