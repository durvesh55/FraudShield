"""Outgoing email. Without an SMTP server, development and tests write messages to <data>/outbox instead."""

from __future__ import annotations

import asyncio
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger("fraudshield.mail")


def _deliver(message: EmailMessage) -> None:
    s = get_settings()
    if not s.smtp_host:
        outbox = s.data_dir / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        text = f"To: {message['To']}\nSubject: {message['Subject']}\n\n{message.get_content()}"
        (outbox / f"{int(time.time() * 1000)}-{secrets.token_hex(3)}.txt").write_text(text, encoding="utf-8", newline="\n")
        return
    context = ssl.create_default_context()
    if s.smtp_security == "tls":
        client: smtplib.SMTP = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20, context=context)
    else:
        client = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)
    with client:
        if s.smtp_security == "starttls":
            client.starttls(context=context)
        if s.smtp_username:
            client.login(s.smtp_username, s.smtp_password or "")
        client.send_message(message)


async def send(to: str, subject: str, body: str) -> None:
    """Never raises: a mail problem is logged and must not change what the caller tells the browser."""
    s = get_settings()
    if not s.mail_available:
        return
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = s.mail_from, to, subject
    message.set_content(body)
    try:
        await asyncio.to_thread(_deliver, message)
    except (OSError, smtplib.SMTPException) as exc:
        log.error("email could not be sent", extra={"fields": {"subject": subject, "error": type(exc).__name__}})
