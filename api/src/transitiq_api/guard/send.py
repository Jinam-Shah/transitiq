"""Sending: Web Push with VAPID (pywebpush) and email over SMTP (Gmail app password) (D-039).

Both are optional. Without VAPID keys or SMTP credentials the runner reports the channel as
not configured and sends nothing; keys and passwords come only from the environment.
"""

from __future__ import annotations

import json
import logging
import smtplib
from email.message import EmailMessage

log = logging.getLogger(__name__)


class Pusher:
    def __init__(self, private_key: str | None, subject: str):
        self.private_key = private_key
        self.subject = subject

    @property
    def enabled(self) -> bool:
        return bool(self.private_key)

    def send(self, sub: dict, payload: dict) -> str:
        """ "sent", "gone" (the browser dropped the subscription: forget it) or "failed: ..."."""
        from pywebpush import WebPushException, webpush

        try:
            webpush(
                subscription_info={
                    "endpoint": sub["endpoint"],
                    "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
                },
                data=json.dumps(payload),
                vapid_private_key=self.private_key,
                vapid_claims={"sub": self.subject},
                ttl=3600,  # deliver within the hour if the phone is asleep, then drop it
                timeout=10,
            )
            return "sent"
        except WebPushException as exc:
            code = getattr(exc.response, "status_code", None)
            if code in (404, 410):
                return "gone"
            log.warning("push failed (%s): %s", code, exc)
            return f"failed: {code or exc}"
        except Exception as exc:  # network trouble: try again next run
            log.warning("push failed: %s", exc)
            return f"failed: {type(exc).__name__}"


class Mailer:
    def __init__(
        self, host: str, port: int, user: str | None, password: str | None, sender: str | None
    ):
        self.host, self.port = host, port
        self.user, self.password = user, password
        self.sender = sender or user

    @property
    def enabled(self) -> bool:
        return bool(self.user and self.password)

    def send(self, to: str, subject: str, text: str, html: str | None = None) -> str:
        msg = EmailMessage()
        msg["From"] = f"TransitIQ <{self.sender}>"
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(text)
        if html:
            msg.add_alternative(html, subtype="html")
        try:
            with smtplib.SMTP(self.host, self.port, timeout=20) as smtp:
                smtp.starttls()
                smtp.login(self.user, self.password)
                smtp.send_message(msg)
            return "sent"
        except (smtplib.SMTPException, OSError) as exc:
            log.warning("email failed: %s", exc)
            return f"failed: {type(exc).__name__}"
