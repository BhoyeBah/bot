"""Stratégie de suivi de tendance (CDC §6).

Croisement EMA 50/200 filtré par l'ADX, calibré pour l'amplitude de l'Or.
Signal long quand EMA rapide > EMA lente et tendance confirmée (ADX > seuil) ;
inverse pour le short. La confiance croît avec la force de tendance (ADX) et
l'écartement relatif des moyennes.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from ..enums import Side
from ..indicators import adx, ema
from ..models import Signal
from .base import Strategy


class TrendFollowing(Strategy):
    name = "trend_following"
    default_timeframe = "H1"

    @staticmethod
    def default_params() -> dict[str, Any]:
        return {"ema_fast": 50, "ema_slow": 200, "adx_period": 14, "adx_threshold": 20}

    @property
    def min_bars(self) -> int:
        return int(self.params["ema_slow"]) + 10

    def generate(self, df: pd.DataFrame) -> Signal:
        if len(df) < self.min_bars:
            return self._hold(df, "historique insuffisant")
        p = self.params
        close = df["close"]
        ema_fast = ema(close, p["ema_fast"])
        ema_slow = ema(close, p["ema_slow"])
        adx_val = adx(df, p["adx_period"])

        f, s, a = ema_fast.iloc[-1], ema_slow.iloc[-1], adx_val.iloc[-1]
        f_prev, s_prev = ema_fast.iloc[-2], ema_slow.iloc[-2]

        # Entrée UNIQUEMENT au croisement des EMA (CDC §6 : "croisement"), pas à
        # chaque barre en tendance — évite le sur-trading et le réengagement
        # après un stop. On ne tient donc qu'une position par mouvement.
        crossed_up = f > s and f_prev <= s_prev
        crossed_down = f < s and f_prev >= s_prev
        if not (crossed_up or crossed_down):
            return self._hold(df, "pas de croisement EMA")

        # Filtre de tendance : croisement confirmé seulement si l'ADX est suffisant.
        if pd.isna(a) or a < p["adx_threshold"]:
            return self._hold(df, f"croisement ignoré, tendance faible (ADX={a:.1f})")

        spread = abs(f - s) / s
        # Confiance: combine force de tendance et écart des EMA, bornée à 1.
        conf = min(1.0, (a - p["adx_threshold"]) / 40.0 + min(spread * 50, 0.5))
        side = Side.BUY if crossed_up else Side.SELL
        return Signal(
            strategy=self.name,
            side=side,
            confidence=round(max(conf, 0.1), 3),
            time=df.index[-1].to_pydatetime(),
            price=float(close.iloc[-1]),
            reason=f"croisement EMA{p['ema_fast']}/{p['ema_slow']}, ADX={a:.1f}",
            meta={"ema_fast": float(f), "ema_slow": float(s), "adx": float(a)},
        )
