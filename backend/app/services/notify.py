"""Email delivery: SMTP when configured, otherwise .eml files in the outbox folder (visible in Admin)."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from pathlib import Path

from app.core.config import get_settings
from app.core.db import utcnow
from app.core.logging import log

logger = logging.getLogger("tenderlens.notify")


def send_email(to: str, subject: str, text: str, html: str | None = None, attachments: list[tuple[str, bytes, str]] | None = None) -> str:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = s.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    for name, data, mime in attachments or []:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    if s.smtp_host:
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as smtp:
                smtp.starttls()
                if s.smtp_user:
                    smtp.login(s.smtp_user, s.smtp_password)
                smtp.send_message(msg)
            return "sent"
        except Exception as e:
            log(logger, "smtp failed, writing to outbox", logging.WARNING, error=repr(e))
    name = f"{utcnow().strftime('%Y%m%d-%H%M%S-%f')}-{to.replace('@', '_at_')}.eml"
    (s.outbox_dir / name).write_bytes(bytes(msg))
    return "outbox"


def list_outbox(limit: int = 50) -> list[dict]:
    d: Path = get_settings().outbox_dir
    files = sorted(d.glob("*.eml"), reverse=True)[:limit]
    out = []
    for f in files:
        head = f.read_text(encoding="utf-8", errors="ignore")[:2000]
        subject = next((ln[9:] for ln in head.splitlines() if ln.startswith("Subject: ")), "")
        to = next((ln[4:] for ln in head.splitlines() if ln.startswith("To: ")), "")
        out.append({"file": f.name, "to": to, "subject": subject, "size": f.stat().st_size})
    return out
