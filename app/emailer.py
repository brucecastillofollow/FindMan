from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage


class EmailerError(RuntimeError):
    pass


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def send_email(*, to_address: str, subject: str, body: str) -> None:
    host = os.getenv("SMTP_HOST")
    port_raw = os.getenv("SMTP_PORT", "587")
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    mail_from = os.getenv("SMTP_FROM")
    use_tls = _env_bool("SMTP_TLS", True)

    if not host or not mail_from:
        raise EmailerError(
            "SMTP is not configured. Set SMTP_HOST and SMTP_FROM (and optionally SMTP_PORT/SMTP_USERNAME/SMTP_PASSWORD/SMTP_TLS)."
        )

    try:
        port = int(port_raw)
    except ValueError as e:
        raise EmailerError(f"Invalid SMTP_PORT: {port_raw}") from e

    msg = EmailMessage()
    msg["From"] = mail_from
    msg["To"] = to_address
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP(host, port, timeout=30) as smtp:
        smtp.ehlo()
        if use_tls:
            smtp.starttls()
            smtp.ehlo()
        if username:
            smtp.login(username, password or "")
        smtp.send_message(msg)
