"""Flux de données simulé (paper trading / démonstration hors Windows).

Génère un historique XAUUSD réaliste (marche aléatoire géométrique avec
volatilité de type Or) ou rejoue un CSV existant, puis se "déroule" bougie par
bougie. Permet de faire tourner le bot de bout en bout sans terminal MT5.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from ..enums import Timeframe
from ..models import SymbolSpec, Tick
from .feed import MarketDataFeed


def generate_ohlc(
    bars: int,
    timeframe: str = "M15",
    start_price: float = 2000.0,
    seed: int | None = 42,
    start: datetime | None = None,
    annual_vol: float = 0.16,
    drift: float = 0.0,
) -> pd.DataFrame:
    """Génère un DataFrame OHLC synthétique mais plausible pour XAUUSD."""
    rng = np.random.default_rng(seed)
    tf = Timeframe(timeframe)
    dt = tf.seconds
    # Volatilité par barre à partir d'une vol annualisée (~ marché continu).
    bars_per_year = 365 * 24 * 3600 / dt
    sigma = annual_vol / np.sqrt(bars_per_year)
    mu = drift / bars_per_year

    start = start or (datetime.now(timezone.utc) - timedelta(seconds=dt * bars))
    times = [start + timedelta(seconds=dt * i) for i in range(bars)]

    returns = rng.normal(mu - 0.5 * sigma**2, sigma, size=bars)
    closes = start_price * np.exp(np.cumsum(returns))
    opens = np.empty(bars)
    opens[0] = start_price
    opens[1:] = closes[:-1]

    # Mèches intra-barre proportionnelles à la volatilité.
    wick = np.abs(rng.normal(0, sigma, size=bars)) * closes
    highs = np.maximum(opens, closes) + wick
    lows = np.minimum(opens, closes) - wick
    volume = rng.integers(50, 500, size=bars).astype(float)
    # Spread variable (en points de 0.01) : plus large hors session.
    spread = rng.integers(15, 45, size=bars).astype(float)

    df = pd.DataFrame(
        {
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volume,
            "spread_points": spread,
        },
        index=pd.DatetimeIndex(times, name="time"),
    ).round(2)
    return df


class SimulatedFeed(MarketDataFeed):
    """Flux rejouable. Utilisé par le paper trading et la démo.

    `advance()` avance d'une barre et expose l'historique jusqu'à la barre
    courante via `history()`, reproduisant un déroulé temps réel.
    """

    def __init__(
        self,
        spec: SymbolSpec,
        data: pd.DataFrame | None = None,
        bars: int = 5000,
        timeframe: str = "M15",
        seed: int | None = 42,
        warmup: int = 250,
        continuous: bool = False,
        chunk: int = 2000,
    ):
        self._spec = spec
        self._df = (
            data
            if data is not None
            else generate_ohlc(bars, timeframe=timeframe, start_price=2000.0, seed=seed)
        )
        self._tf = timeframe
        self._cursor = min(warmup, len(self._df) - 1)
        # Mode continu : régénère des barres à la volée pour un service permanent
        # (paper trading 24/7 sur VPS). Le flux ne s'épuise jamais.
        self._continuous = continuous
        self._chunk = chunk
        self._seed = seed if seed is not None else 0

    def symbol_spec(self) -> SymbolSpec:
        return self._spec

    def history(self, timeframe: str, count: int) -> pd.DataFrame:
        # Le flux simulé est mono-timeframe ; on sert la fenêtre demandée.
        lo = max(0, self._cursor - count + 1)
        return self._df.iloc[lo : self._cursor + 1].copy()

    def current_tick(self) -> Tick:
        row = self._df.iloc[self._cursor]
        spread = float(row["spread_points"]) * self._spec.point
        mid = float(row["close"])
        half = spread / 2.0
        return Tick(time=row.name.to_pydatetime(), bid=mid - half, ask=mid + half)

    # --- Contrôle du déroulé (spécifique au flux simulé) ---
    def advance(self) -> bool:
        """Avance d'une barre. Renvoie False si fin des données.

        En mode continu, génère un nouveau bloc de barres plutôt que de
        s'arrêter — le service de paper trading tourne alors indéfiniment.
        """
        if self._cursor >= len(self._df) - 1:
            if not self._continuous:
                return False
            self._extend()
        self._cursor += 1
        return True

    def _extend(self) -> None:
        """Génère un bloc de barres prolongeant la série courante."""
        last = self._df.iloc[-1]
        step = Timeframe(self._tf).seconds
        next_start = last.name.to_pydatetime() + timedelta(seconds=step)
        self._seed += 1
        block = generate_ohlc(
            self._chunk, timeframe=self._tf, start_price=float(last["close"]),
            seed=self._seed, start=next_start,
        )
        self._df = pd.concat([self._df, block])
        # Borne la mémoire : ne conserve qu'une fenêtre glissante récente.
        max_keep = self._chunk * 5
        if len(self._df) > max_keep:
            drop = len(self._df) - max_keep
            self._df = self._df.iloc[drop:]
            self._cursor -= drop

    @property
    def exhausted(self) -> bool:
        return self._cursor >= len(self._df) - 1

    @property
    def full_frame(self) -> pd.DataFrame:
        return self._df
