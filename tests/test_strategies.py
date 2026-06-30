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


def _v_shape(down_to_up=True, n=140):
    """Série en V (ou Λ) provoquant un croisement EMA franc vers la fin."""
    idx = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")
    half = n // 2
    if down_to_up:
        a = np.linspace(2100, 1900, half)
        b = np.linspace(1900, 2250, n - half)
    else:
        a = np.linspace(1900, 2100, half)
        b = np.linspace(2100, 1750, n - half)
    close = np.concatenate([a, b])
    return pd.DataFrame(
        {"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 100},
        index=idx,
    )


def _scan_sides(strategy, df):
    """Renvoie l'ensemble des signaux émis en déroulant le df barre par barre."""
    sides = []
    for i in range(strategy.min_bars, len(df) + 1):
        sides.append(strategy.generate(df.iloc[:i]).side)
    return sides


def test_trend_following_signals_on_golden_cross():
    # Croisement haussier (golden cross) -> au moins un BUY émis, jamais à chaque barre.
    s = TrendFollowing(params={"ema_fast": 10, "ema_slow": 30, "adx_period": 14,
                               "adx_threshold": 0})
    sides = _scan_sides(s, _v_shape(down_to_up=True))
    assert Side.BUY in sides
    # Entrée au croisement uniquement : pas un BUY à chaque barre.
    assert sides.count(Side.BUY) <= 3


def test_trend_following_signals_on_death_cross():
    s = TrendFollowing(params={"ema_fast": 10, "ema_slow": 30, "adx_period": 14,
                               "adx_threshold": 0})
    sides = _scan_sides(s, _v_shape(down_to_up=False))
    assert Side.SELL in sides


def test_trend_following_holds_without_cross():
    # Tendance haussière établie sans nouveau croisement -> HOLD (pas de sur-trading).
    df = _trending(slope=1.0)
    assert TrendFollowing().generate(df).side is Side.HOLD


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
