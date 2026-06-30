"""Stratégie de retournement (Mean Reversion) — CDC §6.

RSI en zone de surachat/survente combiné aux bandes de Bollinger élargies
(volatilité de l'Or). On achète quand le prix perfore la bande basse ET que le
RSI est survendu ; on vend dans le cas symétrique. Contre-tendance : à utiliser
de préférence hors tendance forte.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from ..enums import Side
from ..indicators import bollinger_bands, rsi
from ..models import Signal
from .base import Strategy


class MeanReversion(Strategy):
    name = "mean_reversion"
    default_timeframe = "M15"

    @staticmethod
    def default_params() -> dict[str, Any]:
        return {
            "rsi_period": 14,
            "rsi_overbought": 70,
            "rsi_oversold": 30,
            "bb_period": 20,
            "bb_std": 2.5,
        }

    @property
    def min_bars(self) -> int:
        return max(int(self.params["bb_period"]), int(self.params["rsi_period"])) + 10

    def generate(self, df: pd.DataFrame) -> Signal:
        if len(df) < self.min_bars:
            return self._hold(df, "historique insuffisant")
        p = self.params
        close = df["close"]
        rsi_val = rsi(close, p["rsi_period"]).iloc[-1]
        lower, mid, upper = bollinger_bands(close, p["bb_period"], p["bb_std"])
        price = float(close.iloc[-1])
        lo, up = lower.iloc[-1], upper.iloc[-1]
        if pd.isna(rsi_val) or pd.isna(lo):
            return self._hold(df, "indicateurs non disponibles")

        if price <= lo and rsi_val <= p["rsi_oversold"]:
            conf = min(1.0, (p["rsi_oversold"] - rsi_val) / p["rsi_oversold"] + 0.3)
            return Signal(
                strategy=self.name, side=Side.BUY, confidence=round(max(conf, 0.2), 3),
                time=df.index[-1].to_pydatetime(), price=price,
                reason=f"survente RSI={rsi_val:.1f} sous BB basse",
                meta={"rsi": float(rsi_val), "bb_lower": float(lo)},
            )
        if price >= up and rsi_val >= p["rsi_overbought"]:
            conf = min(1.0, (rsi_val - p["rsi_overbought"]) / (100 - p["rsi_overbought"]) + 0.3)
            return Signal(
                strategy=self.name, side=Side.SELL, confidence=round(max(conf, 0.2), 3),
                time=df.index[-1].to_pydatetime(), price=price,
                reason=f"surachat RSI={rsi_val:.1f} au-dessus BB haute",
                meta={"rsi": float(rsi_val), "bb_upper": float(up)},
            )
        return self._hold(df, f"neutre (RSI={rsi_val:.1f})")
