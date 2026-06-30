import numpy as np
import pandas as pd

from goldbot.enums import Side
from goldbot.strategies import MeanReversion, TrendFollowing, build_strategies


def _trending(n=300, slope=0.5):
    idx = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")
    close = 2000 + np.arange(n) * slope
    return pd.DataFrame(
        {"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 100},
        index=idx,
    )


def test_trend_following_detects_uptrend():
    df = _trending(slope=1.0)
    sig = TrendFollowing().generate(df)
    assert sig.side is Side.BUY
    assert 0 < sig.confidence <= 1


def test_trend_following_detects_downtrend():
    df = _trending(slope=-1.0)
    sig = TrendFollowing().generate(df)
    assert sig.side is Side.SELL


def test_trend_following_holds_when_short_history():
    df = _trending(n=50)
    sig = TrendFollowing().generate(df)
    assert sig.side is Side.HOLD


def test_mean_reversion_signal_or_hold():
    # Série bruitée -> doit produire un signal valide (BUY/SELL/HOLD) sans erreur.
    rng = np.random.default_rng(3)
    n = 200
    idx = pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC")
    close = 2000 + np.cumsum(rng.normal(size=n))
    df = pd.DataFrame(
        {"open": close, "high": close + 2, "low": close - 2, "close": close, "volume": 100},
        index=idx,
    )
    sig = MeanReversion().generate(df)
    assert sig.side in (Side.BUY, Side.SELL, Side.HOLD)
    assert 0 <= sig.confidence <= 1


def test_build_strategies_from_config(config):
    strategies = build_strategies(config)
    assert len(strategies) >= 1
    names = {s.name for s in strategies}
    assert "trend_following" in names
