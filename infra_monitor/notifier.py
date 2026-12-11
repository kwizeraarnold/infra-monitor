"""Alert delivery: one interface, several channels (polymorphism)."""

from __future__ import annotations

import logging
import smtplib
from abc import ABC, abstractmethod
from email.message import EmailMessage

from .models import Alert, Severity

log = logging.getLogger(__name__)


class Notifier(ABC):
    """Sends alerts at or above a minimum severity."""

    def __init__(self, min_severity: Severity = Severity.WARNING) -> None:
        self.min_severity = min_severity

    def notify(self, alerts: list[Alert]) -> int:
        """Filter by severity, send, and return how many alerts were sent."""
        selected = [a for a in alerts if not a.severity < self.min_severity]
        if not selected:
            return 0
        try:
            self._send(selected)
        except (OSError, smtplib.SMTPException) as exc:
            log.error("%s failed: %s", type(self).__name__, exc)
            return 0
        return len(selected)

    @abstractmethod
    def _send(self, alerts: list[Alert]) -> None:
        """Deliver the alerts through this channel."""


class ConsoleNotifier(Notifier):
    """Prints alerts; used in development and tests."""

    def _send(self, alerts: list[Alert]) -> None:
        for alert in alerts:
            print(alert)


class EmailNotifier(Notifier):
    """Sends one summary email per run through an SMTP server."""

    def __init__(self, host: str, port: int, sender: str, recipients: list[str],
                 username: str | None = None, password: str | None = None,
                 use_tls: bool = True, min_severity: Severity = Severity.CRITICAL) -> None:
        super().__init__(min_severity)
        if not recipients:
            raise ValueError("at least one recipient is required")
        self.host, self.port, self.sender, self.recipients = host, port, sender, recipients
        self.username, self.password, self.use_tls = username, password, use_tls

    def build_message(self, alerts: list[Alert]) -> EmailMessage:
        worst = max(a.severity.value for a in alerts)
        msg = EmailMessage()
        msg["Subject"] = f"[{Severity(worst).name}] {len(alerts)} infrastructure alert(s)"
        msg["From"] = self.sender
        msg["To"] = ", ".join(self.recipients)
        msg.set_content("\n".join(str(a) for a in alerts))
        return msg

    def _send(self, alerts: list[Alert]) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=10) as smtp:
            if self.use_tls:
                smtp.starttls()
            if self.username:
                smtp.login(self.username, self.password or "")
            smtp.send_message(self.build_message(alerts))
