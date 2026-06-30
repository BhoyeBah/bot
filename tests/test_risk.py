from datetime import datetime, timezone


from goldbot.brokers.base import AccountState
from goldbot.data.simulated_feed import generate_ohlc
from goldbot.enums import Side
from goldbot.models import Signal, Tick
from goldbot.news import NewsFilter
from goldbot.risk import KillSwitch, RiskManager

RISK_CFG = {
    "risk_per_trade_pct": 1.0,
    "max_open_positions": 3,
    "max_daily_drawdown_pct": 5.0,
    "max_global_drawdown_pct": 15.0,
    "max_spread_points": 50,
    "atr_period": 14,
    "atr_stop_multiplier": 2.0,
    "take_profit_rr": 1.5,
    "min_lot": 0.01,
    "max_lot": 5.0,
}


def _df():
    return generate_ohlc(500, timeframe="M15", seed=11)


def _signal():
    df = _df()
    return Signal(
        strategy="trend_following", side=Side.BUY, confidence=0.8,
        time=df.index[-1].to_pydatetime(), price=float(df["close"].iloc[-1]),
    ), df


def _mgr(kill=None, news=None):
    return RiskManager(RISK_CFG, _spec(), kill or KillSwitch(), news)


def _spec():
    from goldbot.models import SymbolSpec
    return SymbolSpec("XAUUSD", 100, 0.01, 2, 0.01, 50, 0.01, 1.0)


def _tick(df, spread_points=10):
    mid = float(df["close"].iloc[-1])
    half = spread_points * 0.01 / 2
    return Tick(time=df.index[-1].to_pydatetime(), bid=mid - half, ask=mid + half)


def test_approves_and_sizes_position():
    sig, df = _signal()
    mgr = _mgr()
    acct = AccountState(balance=10000, equity=10000, open_positions=[])
    decision = mgr.evaluate(sig, df, acct, _tick(df))
    assert decision.approved
    assert decision.order is not None
    # SL et TP obligatoires (CDC §7.1).
    assert decision.order.stop_loss > 0
    assert decision.order.take_profit > 0
    assert RISK_CFG["min_lot"] <= decision.order.volume <= RISK_CFG["max_lot"]


def test_position_size_respects_risk():
    """Le risque réel (distance SL × valeur point × volume) ≈ risque cible."""
    sig, df = _signal()
    mgr = _mgr()
    acct = AccountState(balance=10000, equity=10000, open_positions=[])
    decision = mgr.evaluate(sig, df, acct, _tick(df))
    order = decision.order
    entry = _tick(df).ask
    stop_points = abs(entry - order.stop_loss) / 0.01
    risk_usd = stop_points * 1.0 * order.volume
    # confiance 0.8 -> risque cible 1% * 0.8 = 0.8% de 10000 = 80 USD (± arrondi lot).
    assert risk_usd <= 100


def test_spread_filter_blocks():
    sig, df = _signal()
    mgr = _mgr()
    acct = AccountState(balance=10000, equity=10000, open_positions=[])
    decision = mgr.evaluate(sig, df, acct, _tick(df, spread_points=80))
    assert not decision.approved
    assert "spread" in decision.reason


def test_max_positions_blocks():
    sig, df = _signal()
    mgr = _mgr()
    acct = AccountState(balance=10000, equity=10000, open_positions=[object(), object(), object()])
    decision = mgr.evaluate(sig, df, acct, _tick(df))
    assert not decision.approved


def test_kill_switch_blocks():
    sig, df = _signal()
    kill = KillSwitch()
    kill.engage("test")
    mgr = _mgr(kill=kill)
    acct = AccountState(balance=10000, equity=10000, open_positions=[])
    assert not mgr.evaluate(sig, df, acct, _tick(df)).approved


def test_global_drawdown_engages_kill_switch():
    mgr = _mgr()
    now = datetime(2024, 1, 1, tzinfo=timezone.utc)
    mgr.update_equity(10000, now)
    mgr.update_equity(8000, now)  # -20% > 15%
    assert mgr.kill.engaged


def test_daily_drawdown_halts():
    mgr = _mgr()
    now = datetime(2024, 1, 1, 10, tzinfo=timezone.utc)
    mgr.update_equity(10000, now)
    mgr.update_equity(9400, now)  # -6% > 5% journalier
    assert mgr.daily_halt


def test_news_window_blocks():
    sig, df = _signal()
    ev = df.index[-1].to_pydatetime().strftime("%Y-%m-%d %H:%M")
    news = NewsFilter(events=[ev], block_before_min=15, block_after_min=15)
    mgr = _mgr(news=news)
    acct = AccountState(balance=10000, equity=10000, open_positions=[])
    decision = mgr.evaluate(sig, df, acct, _tick(df))
    assert not decision.approved
    assert "macro" in decision.reason or "news" in decision.reason.lower()
