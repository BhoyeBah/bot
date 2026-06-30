"""Interface commune des stratégies (architecture plugin, CDC §5.2.2 / §6).

Chaque stratégie est un module indépendant qui reçoit l'historique OHLC et
produit un `Signal` normalisé (BUY/SELL/HOLD + score de confiance ∈ [0,1]).
Les stratégies sont SANS état de position : elles ne décident pas du
dimensionnement ni de l'exécution — c'est le rôle du Risk Manager (CDC §7).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import pandas as pd

from ..enums import Side
from ..models import Signal


class Strategy(ABC):
    #: Identifiant unique (clé de configuration / registre).
    name: str = "base"
    #: Timeframe par défaut si non surchargé en config.
    default_timeframe: str = "M15"

    def __init__(self, params: dict[str, Any] | None = None, weight: float = 1.0,
                 timeframe: str | None = None):
        self.params = {**self.default_params(), **(params or {})}
        self.weight = weight
        self.timeframe = timeframe or self.default_timeframe

    @staticmethod
    def default_params() -> dict[str, Any]:
        return {}

    @property
    def min_bars(self) -> int:
        """Nombre minimal de bougies nécessaires pour produire un signal."""
        return 200

    @abstractmethod
    def generate(self, df: pd.DataFrame) -> Signal:
        """Calcule le signal à partir de l'historique OHLC clos."""

    # Helper commun pour fabriquer un HOLD.
    def _hold(self, df: pd.DataFrame, reason: str = "") -> Signal:
        last = df.iloc[-1]
        return Signal(
            strategy=self.name,
            side=Side.HOLD,
            confidence=0.0,
            time=df.index[-1].to_pydatetime(),
            price=float(last["close"]),
            reason=reason,
        )
