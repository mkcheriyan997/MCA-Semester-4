"""Minimal development mail sender (targets Mailpit in development)."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.core.config import Settings, get_settings


def send_mail(to: str, subject: str, body: str, settings: Settings | None = None) -> str:
    s = settings or get_settings()
    msg = EmailMessage()
    msg["From"] = s.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_s) as smtp:
        smtp.send_message(msg)
    return msg["Subject"]
