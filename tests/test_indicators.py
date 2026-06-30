import numpy as np
import pandas as pd

from goldbot.indicators import adx, atr, bollinger_bands, ema, rsi


def test_ema_matches_pandas():
    s = pd.Series([1, 2, 3, 4, 5], dtype=float)
    assert np.isclose(ema(s, 2).iloc[-1], s.ewm(span=2, adjust=False).mean().iloc[-1])


def test_rsi_bounds():
    s = pd.Series(np.cumsum(np.random.default_rng(0).normal(size=300)) + 100)
    r = rsi(s, 14).dropna()
    assert (r >= 0).all() and (r <= 100).all()


def test_rsi_all_gains_is_100():
    s = pd.Series(np.arange(1, 50, dtype=float))  # strictement croissant
    assert rsi(s, 14).iloc[-1] == 100.0


def test_atr_positive():
    df = _ohlc()
    a = atr(df, 14).dropna()
    assert (a > 0).all()


def test_bollinger_order():
    s = pd.Series(np.random.default_rng(1).normal(100, 5, 200))
    lower, mid, upper = bollinger_bands(s, 20, 2.0)
    valid = ~mid.isna()
    assert (lower[valid] <= mid[valid]).all()
    assert (mid[valid] <= upper[valid]).all()


def test_adx_bounds():
    df = _ohlc()
    a = adx(df, 14).dropna()
    assert (a >= 0).all() and (a <= 100).all()


def _ohlc() -> pd.DataFrame:
    rng = np.random.default_rng(2)
    close = np.cumsum(rng.normal(size=300)) + 2000
    high = close + np.abs(rng.normal(size=300))
    low = close - np.abs(rng.normal(size=300))
    open_ = close + rng.normal(size=300) * 0.1
    idx = pd.date_range("2024-01-01", periods=300, freq="15min", tz="UTC")
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close}, index=idx
    )
