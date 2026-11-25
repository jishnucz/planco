"""Outgoing e-mail (password reset links; feedback and contact messages to KBP_FEEDBACK_TO), through any SMTP service set in the environment.

KBP_SMTP_HOST, KBP_SMTP_PORT (587 = STARTTLS, 465 = SSL), KBP_SMTP_USER, KBP_SMTP_PASSWORD, KBP_MAIL_FROM.
Without KBP_SMTP_HOST nothing is sent and send_mail returns False; the caller decides what to do instead.
"""
from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage


def configured() -> bool:
    return bool(os.environ.get("KBP_SMTP_HOST"))


def send_mail(to: str, subject: str, body: str, reply_to: str | None = None) -> bool:
    host = os.environ.get("KBP_SMTP_HOST")
    if not host:
        return False
    port = int(os.environ.get("KBP_SMTP_PORT", "587"))
    user, password = os.environ.get("KBP_SMTP_USER", ""), os.environ.get("KBP_SMTP_PASSWORD", "")
    msg = EmailMessage()
    msg["From"] = os.environ.get("KBP_MAIL_FROM", user)
    msg["To"] = to
    msg["Subject"] = subject
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ctx, timeout=20) as smtp:
            if user:
                smtp.login(user, password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=20) as smtp:
            smtp.starttls(context=ctx)
            if user:
                smtp.login(user, password)
            smtp.send_message(msg)
    return True
