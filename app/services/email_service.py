"""Email notifications over SMTP (STARTTLS). Without SMTP_HOST, messages are only logged."""
import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.config import settings

log = logging.getLogger(__name__)


def send_email(to: str, subject: str, body: str) -> None:
    subject = " ".join(subject.split())  # headers cannot contain line breaks
    if not settings.smtp_host:
        log.info("NOTIFY %s: %s", to, subject)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password or "")
            smtp.send_message(msg)
    except Exception as exc:  # a mail failure must never break the request
        log.warning("Could not email %s: %s", to, exc)
