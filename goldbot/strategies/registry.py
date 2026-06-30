"""Registre / fabrique de stratégies (architecture plugin, CDC §5.2.2).

Construit les stratégies activées à partir de la configuration. Ajouter une
nouvelle stratégie = créer une classe `Strategy` et l'enregistrer ici, sans
toucher au moteur (CDC §12 : scalabilité).
"""
from __future__ import annotations

from typing import Type

from ..config import Config
from .base import Strategy
from .breakout import Breakout
from .mean_reversion import MeanReversion
from .trend_following import TrendFollowing

REGISTRY: dict[str, Type[Strategy]] = {
    TrendFollowing.name: TrendFollowing,
    MeanReversion.name: MeanReversion,
    Breakout.name: Breakout,
}


def build_strategies(config: Config) -> list[Strategy]:
    """Instancie les stratégies activées (`enabled: true`) de la config."""
    strategies: list[Strategy] = []
    sessions = config.sessions
    point = config.fallback_symbol_spec().point

    for name, spec in config.strategies.items():
        if not spec.get("enabled", False):
            continue
        cls = REGISTRY.get(name)
        if cls is None:
            raise ValueError(f"Stratégie inconnue dans la config: {name!r}")
        params = dict(spec.get("params", {}))

        # Injection des fenêtres de session pour le breakout.
        if name == Breakout.name:
            rng = sessions.get(params.get("range_session", "asian"), {})
            brk = sessions.get(params.get("breakout_session", "london"), {})
            params.update(
                range_start=rng.get("start", "00:00"),
                range_end=rng.get("end", "07:00"),
                breakout_start=brk.get("start", "07:00"),
                breakout_end=brk.get("end", "16:00"),
                point=point,
            )

        strategies.append(
            cls(params=params, weight=float(spec.get("weight", 1.0)),
                timeframe=spec.get("timeframe"))
        )
    return strategies
