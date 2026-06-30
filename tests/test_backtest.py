from goldbot.backtest import BacktestEngine
from goldbot.backtest.engine import aggregate_signals
from goldbot.backtest.metrics import compute_metrics
from goldbot.enums import Side
from goldbot.models import Signal
from goldbot.strategies import build_strategies

from datetime import datetime, timedelta, timezone


def test_backtest_runs_end_to_end(config, ohlc):
    strategies = build_strategies(config)
    engine = BacktestEngine(
        spec=config.fallback_symbol_spec(),
        strategies=strategies,
        risk_config=config.risk,
        initial_balance=config.initial_balance,
        validation_criteria=config.validation,
    )
    result = engine.run(ohlc)
    m = result.metrics
    assert "profit_factor" in m
    assert "sharpe_ratio" in m
    assert "max_drawdown_pct" in m
    assert m["trades"] >= 0
    # La courbe d'équity doit être renseignée.
    assert len(result.equity_curve) > 0


def test_aggregate_prefers_higher_weighted_score():
    t = datetime.now(timezone.utc)
    buy = Signal("a", Side.BUY, 0.9, t, 2000.0)
    sell = Signal("b", Side.SELL, 0.3, t, 2000.0)
    chosen = aggregate_signals([buy, sell], {"a": 1.0, "b": 1.0})
    assert chosen.side is Side.BUY


def test_aggregate_returns_none_on_tie():
    t = datetime.now(timezone.utc)
    buy = Signal("a", Side.BUY, 0.5, t, 2000.0)
    sell = Signal("b", Side.SELL, 0.5, t, 2000.0)
    assert aggregate_signals([buy, sell], {"a": 1.0, "b": 1.0}) is None


def test_metrics_on_known_curve():
    from goldbot.models import Trade

    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    trades = [
        Trade(Side.BUY, 1, 2000, 2010, start, start + timedelta(hours=1), pnl=10),
        Trade(Side.BUY, 1, 2010, 2005, start, start + timedelta(hours=2), pnl=-5),
        Trade(Side.BUY, 1, 2005, 2025, start, start + timedelta(hours=3), pnl=20),
    ]
    curve = [
        (start, 10000.0),
        (start + timedelta(hours=1), 10010.0),
        (start + timedelta(hours=2), 10005.0),
        (start + timedelta(hours=3), 10025.0),
    ]
    m = compute_metrics(trades, curve, 10000.0)
    assert m["trades"] == 3
    assert m["wins"] == 2
    assert m["profit_factor"] == 30 / 5
    assert m["expectancy_per_trade"] == round((10 - 5 + 20) / 3, 2)
