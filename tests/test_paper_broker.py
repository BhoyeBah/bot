from datetime import datetime, timezone

from goldbot.brokers.paper_broker import PaperBroker
from goldbot.enums import CloseReason, OrderType, Side
from goldbot.models import Candle, Order, Tick


def _tick(bid, ask):
    return Tick(time=datetime(2024, 1, 1, tzinfo=timezone.utc), bid=bid, ask=ask)


def test_open_and_close_profit(spec):
    broker = PaperBroker(spec, initial_balance=10000, slippage_points=0)
    order = Order(side=Side.BUY, volume=1.0, stop_loss=1990.0, take_profit=2020.0)
    res = broker.send_order(order, _tick(2000.0, 2000.0))
    assert res.ok and len(broker.positions()) == 1

    # Clôture à 2010 -> +10 USD * (10/0.01 points? ) : 10 USD move, point_value 1.0/point0.01
    trade = broker.close_position(broker.positions()[0], _tick(2010.0, 2010.0), CloseReason.SIGNAL)
    assert trade is not None
    assert trade.pnl > 0
    assert broker.balance > 10000


def test_idempotent_order(spec):
    broker = PaperBroker(spec, initial_balance=10000)
    order = Order(side=Side.BUY, volume=1.0)
    broker.send_order(order, _tick(2000, 2000))
    res2 = broker.send_order(order, _tick(2000, 2000))  # même id
    assert not res2.ok
    assert len(broker.positions()) == 1


def test_stop_loss_hit_on_bar(spec):
    broker = PaperBroker(spec, initial_balance=10000, slippage_points=0)
    order = Order(side=Side.BUY, volume=1.0, stop_loss=1995.0, take_profit=2050.0)
    broker.send_order(order, _tick(2000, 2000))
    candle = Candle(
        time=datetime(2024, 1, 1, tzinfo=timezone.utc),
        open=2000, high=2001, low=1990, close=1996,
    )
    closed = broker.process_bar(candle)
    assert len(closed) == 1
    assert closed[0].reason is CloseReason.STOP_LOSS
    assert closed[0].pnl < 0


def test_only_market_orders(spec):
    broker = PaperBroker(spec)
    order = Order(side=Side.BUY, volume=1.0, type=OrderType.LIMIT, price=1950)
    res = broker.send_order(order, _tick(2000, 2000))
    assert not res.ok
