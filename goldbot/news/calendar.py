"""Évitement des annonces macro à fort impact (CDC §6 / §7.1).

Suspend les entrées dans une fenêtre de ±N minutes autour des annonces à fort
impact (NFP, CPI, FOMC). En phase 1, le calendrier est fourni statiquement par
la configuration ; une intégration vers un flux de calendrier économique peut
remplacer `_events` sans changer l'API.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..logging_setup import get_logger

log = get_logger("news")


class NewsFilter:
    def __init__(
        self,
        events: list[str] | None = None,
        block_before_min: int = 15,
        block_after_min: int = 15,
        enabled: bool = True,
    ):
        self.enabled = enabled
        self.before = timedelta(minutes=block_before_min)
        self.after = timedelta(minutes=block_after_min)
        self._events: list[datetime] = []
        for raw in events or []:
            try:
                dt = datetime.strptime(raw, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
                self._events.append(dt)
            except ValueError:
                log.warning("Date d'événement macro ignorée (format invalide): %s", raw)

    def is_blocked(self, when: datetime) -> bool:
        """Vrai si `when` tombe dans une fenêtre d'évitement d'annonce."""
        if not self.enabled or not self._events:
            return False
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        for ev in self._events:
            if ev - self.before <= when <= ev + self.after:
                return True
        return False

    def add_event(self, when: datetime) -> None:
        self._events.append(when)
