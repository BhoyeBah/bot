"""Kill switch — arrêt d'urgence manuel et automatique (CDC §7.1).

État partagé entre le moteur, le risk manager et l'API dashboard. Une fois
déclenché, aucune nouvelle entrée n'est autorisée tant qu'il n'est pas
explicitement réarmé.
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone


class KillSwitch:
    def __init__(self) -> None:
        self._engaged = False
        self._reason = ""
        self._since: datetime | None = None
        self._lock = threading.Lock()

    @property
    def engaged(self) -> bool:
        return self._engaged

    @property
    def reason(self) -> str:
        return self._reason

    @property
    def since(self) -> datetime | None:
        return self._since

    def engage(self, reason: str) -> None:
        with self._lock:
            if not self._engaged:
                self._engaged = True
                self._reason = reason
                self._since = datetime.now(timezone.utc)

    def reset(self) -> None:
        with self._lock:
            self._engaged = False
            self._reason = ""
            self._since = None

    def to_dict(self) -> dict:
        return {
            "engaged": self._engaged,
            "reason": self._reason,
            "since": self._since.isoformat() if self._since else None,
        }
