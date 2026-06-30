"""Cache local des données historiques (CDC §5.2.1).

Mise en cache Parquet/CSV pour réduire les appels au terminal et accélérer le
backtesting. CSV est utilisé en repli si pyarrow est absent.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..config import ROOT

CACHE_DIR = ROOT / "data" / "cache"


def _path(symbol: str, timeframe: str, ext: str) -> Path:
    return CACHE_DIR / f"{symbol}_{timeframe}.{ext}"


def save(df: pd.DataFrame, symbol: str, timeframe: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        path = _path(symbol, timeframe, "parquet")
        df.to_parquet(path)
    except Exception:
        path = _path(symbol, timeframe, "csv")
        df.to_csv(path)
    return path


def load(symbol: str, timeframe: str) -> pd.DataFrame | None:
    pq = _path(symbol, timeframe, "parquet")
    csv = _path(symbol, timeframe, "csv")
    if pq.exists():
        try:
            return pd.read_parquet(pq)
        except Exception:
            pass
    if csv.exists():
        return pd.read_csv(csv, index_col=0, parse_dates=True)
    return None
