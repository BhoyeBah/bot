"""Système de notifications et d'alertes (CDC §5.1 / §7.1).

Émet des alertes sur exécution, erreur, ou seuil de risque atteint via
Telegram et/ou email (SMTP). Les canaux non configurés sont silencieusement
ignorés ; les échecs d'envoi n'interrompent jamais le trading.
"""
from __future__ import annotations

import smtplib
import urllib.parse
import urllib.request
from email.mime.text import MIMEText

from ..config import NotificationConfig
from ..logging_setup import get_logger

log = get_logger("notify")


class Notifier:
    def __init__(self, config: NotificationConfig):
        self.cfg = config

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.cfg.telegram_token and self.cfg.telegram_chat_id)

    @property
    def email_enabled(self) -> bool:
        return bool(self.cfg.smtp_host and self.cfg.alert_email_to)

    def send(self, subject: str, message: str, level: str = "INFO") -> None:
        text = f"[GoldBot/{level}] {subject}\n{message}"
        log.info("NOTIFY %s: %s", subject, message)
        if self.telegram_enabled:
            self._telegram(text)
        if self.email_enabled:
            self._email(subject, text)

    def _telegram(self, text: str) -> None:
        try:
            url = f"https://api.telegram.org/bot{self.cfg.telegram_token}/sendMessage"
            data = urllib.parse.urlencode(
                {"chat_id": self.cfg.telegram_chat_id, "text": text}
            ).encode()
            with urllib.request.urlopen(url, data=data, timeout=10) as resp:
                resp.read()
        except Exception as exc:  # pragma: no cover - réseau externe
            log.warning("Échec notification Telegram: %s", exc)

    def _email(self, subject: str, body: str) -> None:
        try:
            msg = MIMEText(body)
            msg["Subject"] = f"GoldBot — {subject}"
            msg["From"] = self.cfg.smtp_user or "goldbot@localhost"
            msg["To"] = self.cfg.alert_email_to
            with smtplib.SMTP(self.cfg.smtp_host, self.cfg.smtp_port, timeout=10) as s:
                s.starttls()
                if self.cfg.smtp_user:
                    s.login(self.cfg.smtp_user, self.cfg.smtp_password or "")
                s.send_message(msg)
        except Exception as exc:  # pragma: no cover - réseau externe
            log.warning("Échec notification email: %s", exc)
