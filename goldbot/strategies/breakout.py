"""Breakout de range de session (Londres/NY) — CDC §6.

Détecte le range de la session asiatique du jour courant, puis génère un signal
sur cassure (+ buffer) pendant la session de Londres ou New York. Capte les
mouvements directionnels au démarrage des grandes sessions sur l'Or.

Les fenêtres de session sont fournies en paramètres (HH:MM UTC) par le registre
depuis la configuration.
"""
from __future__ import annotations

from datetime import time as dtime
from typing import Any

import pandas as pd

from ..enums import Side
from ..models import Signal
from .base import Strategy


def _parse(hhmm: str) -> dtime:
    h, m = hhmm.split(":")
    return dtime(int(h), int(m))


class Breakout(Strategy):
    name = "breakout"
    default_timeframe = "M15"

    @staticmethod
    def default_params() -> dict[str, Any]:
        return {
            "range_start": "00:00",
            "range_end": "07:00",
            "breakout_start": "07:00",
            "breakout_end": "16:00",
            "buffer_points": 10,
            "point": 0.01,
        }

    @property
    def min_bars(self) -> int:
        return 100

    def generate(self, df: pd.DataFrame) -> Signal:
        if len(df) < 20:
            return self._hold(df, "historique insuffisant")
        p = self.params
        now = df.index[-1]
        day = now.normalize()
        r_start, r_end = _parse(p["range_start"]), _parse(p["range_end"])
        b_start, b_end = _parse(p["breakout_start"]), _parse(p["breakout_end"])
        cur_t = now.time()

        # On ne trade que pendant la fenêtre de cassure.
        if not (b_start <= cur_t <= b_end):
            return self._hold(df, "hors fenêtre de cassure")

        # Barres de la session de range, jour courant.
        today = df[df.index.normalize() == day]
        rng = today[(today.index.time >= r_start) & (today.index.time < r_end)]
        if len(rng) < 3:
            return self._hold(df, "range de session incomplet")

        hi = float(rng["high"].max())
        lo = float(rng["low"].min())
        buf = float(p["buffer_points"]) * float(p["point"])
        price = float(df["close"].iloc[-1])
        width = hi - lo
        if width <= 0:
            return self._hold(df, "range nul")

        if price > hi + buf:
            conf = min(1.0, 0.4 + (price - hi) / width)
            return Signal(
                strategy=self.name, side=Side.BUY, confidence=round(conf, 3),
                time=now.to_pydatetime(), price=price,
                reason=f"cassure haussière range {lo:.2f}-{hi:.2f}",
                meta={"range_high": hi, "range_low": lo},
            )
        if price < lo - buf:
            conf = min(1.0, 0.4 + (lo - price) / width)
            return Signal(
                strategy=self.name, side=Side.SELL, confidence=round(conf, 3),
                time=now.to_pydatetime(), price=price,
                reason=f"cassure baissière range {lo:.2f}-{hi:.2f}",
                meta={"range_high": hi, "range_low": lo},
            )
        return self._hold(df, "dans le range")
