"""Interface abstraite d'un flux de données de marché.

Une implémentation fournit l'historique OHLC, le tick courant et les
spécifications du symbole. La gestion des déconnexions/reprise (CDC §5.2.1)
est de la responsabilité de chaque implémentation concrète.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd

from ..models import SymbolSpec, Tick


class MarketDataFeed(ABC):
    @abstractmethod
    def symbol_spec(self) -> SymbolSpec:
        """Spécifications de contrat du symbole (dynamiques en live)."""

    @abstractmethod
    def history(self, timeframe: str, count: int) -> pd.DataFrame:
        """Renvoie les `count` dernières bougies closes.

        DataFrame indexé par `time` (UTC) avec colonnes
        open/high/low/close/volume[/spread_points].
        """

    @abstractmethod
    def current_tick(self) -> Tick:
        """Dernier tick (bid/ask) disponible."""

    def connect(self) -> None:  # noqa: B027 - hook optionnel
        """Établit la connexion. No-op par défaut."""

    def disconnect(self) -> None:  # noqa: B027 - hook optionnel
        """Ferme proprement la connexion. No-op par défaut."""
