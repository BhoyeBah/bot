"""Broker réel : exécution d'ordres via le terminal MT5 du broker XM.

Gère le passage d'ordres au marché avec stop-loss / take-profit, la gestion
des erreurs d'exécution (requote, slippage, rejet) avec nouvelle tentative, et
la synchronisation de l'état interne avec le compte réel (CDC §5.2.3).

À exécuter sur le VPS Windows. Import paresseux du package MetaTrader5.
"""
from __future__ import annotations

import time

from ..enums import CloseReason, OrderStatus, Side
from ..logging_setup import get_logger
from ..models import Order, Position, SymbolSpec, Tick, Trade
from .base import AccountState, Broker, OrderResult

log = get_logger("broker.mt5")


def _import_mt5():
    try:
        import MetaTrader5 as mt5  # type: ignore
    except Exception as exc:  # pragma: no cover - plateforme
        raise RuntimeError(
            "MetaTrader5 indisponible (requiert Windows + terminal MT5)."
        ) from exc
    return mt5


class MT5Broker(Broker):
    def __init__(self, symbol: str, spec: SymbolSpec, deviation: int = 20, max_retries: int = 3):
        self._mt5 = _import_mt5()
        self.symbol = symbol
        self._spec = spec
        self._deviation = deviation
        self._max_retries = max_retries

    def symbol_spec(self) -> SymbolSpec:
        return self._spec

    def account(self) -> AccountState:
        info = self._mt5.account_info()
        if info is None:
            raise ConnectionError("account_info a renvoyé None.")
        return AccountState(
            balance=info.balance,
            equity=info.equity,
            open_positions=self.positions(),
        )

    def positions(self) -> list[Position]:
        raw = self._mt5.positions_get(symbol=self.symbol) or []
        out: list[Position] = []
        for p in raw:
            out.append(
                Position(
                    side=Side.BUY if p.type == self._mt5.POSITION_TYPE_BUY else Side.SELL,
                    volume=p.volume,
                    entry_price=p.price_open,
                    stop_loss=p.sl,
                    take_profit=p.tp,
                    open_time=__import__("datetime").datetime.fromtimestamp(p.time),
                    strategy=p.comment,
                    broker_ticket=p.ticket,
                )
            )
        return out

    def send_order(self, order: Order, tick: Tick) -> OrderResult:
        mt5 = self._mt5
        order_type = mt5.ORDER_TYPE_BUY if order.side is Side.BUY else mt5.ORDER_TYPE_SELL
        last_err = ""
        for attempt in range(1, self._max_retries + 1):
            t = mt5.symbol_info_tick(self.symbol)
            price = t.ask if order.side is Side.BUY else t.bid
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": self.symbol,
                "volume": float(self._spec.round_volume(order.volume)),
                "type": order_type,
                "price": price,
                "sl": float(order.stop_loss or 0.0),
                "tp": float(order.take_profit or 0.0),
                "deviation": self._deviation,
                "magic": 770077,
                "comment": (order.strategy or "goldbot")[:31],
                "type_filling": mt5.ORDER_FILLING_IOC,
                "type_time": mt5.ORDER_TIME_GTC,
            }
            result = mt5.order_send(request)
            if result is None:
                last_err = f"order_send None: {mt5.last_error()}"
            elif result.retcode == mt5.TRADE_RETCODE_DONE:
                order.status = OrderStatus.FILLED
                pos = Position(
                    side=order.side,
                    volume=request["volume"],
                    entry_price=result.price,
                    stop_loss=request["sl"],
                    take_profit=request["tp"],
                    open_time=tick.time,
                    strategy=order.strategy,
                    broker_ticket=getattr(result, "order", None),
                )
                return OrderResult(OrderStatus.FILLED, order, position=pos, retries=attempt - 1)
            else:
                last_err = f"retcode={result.retcode} {getattr(result, 'comment', '')}"
                # Requote / prix invalide -> on retente avec un prix rafraîchi.
                if result.retcode not in (
                    mt5.TRADE_RETCODE_REQUOTE,
                    mt5.TRADE_RETCODE_PRICE_OFF,
                    getattr(mt5, "TRADE_RETCODE_PRICE_CHANGED", -1),
                ):
                    break
            log.warning("Échec ordre (tentative %d/%d): %s", attempt, self._max_retries, last_err)
            time.sleep(0.5 * attempt)
        order.status = OrderStatus.REJECTED
        return OrderResult(OrderStatus.REJECTED, order, error=last_err, retries=self._max_retries)

    def close_position(
        self, position: Position, tick: Tick, reason: CloseReason
    ) -> Trade | None:
        mt5 = self._mt5
        if position.broker_ticket is None:
            return None
        t = mt5.symbol_info_tick(self.symbol)
        close_type = mt5.ORDER_TYPE_SELL if position.side is Side.BUY else mt5.ORDER_TYPE_BUY
        price = t.bid if position.side is Side.BUY else t.ask
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": self.symbol,
            "volume": float(position.volume),
            "type": close_type,
            "position": position.broker_ticket,
            "price": price,
            "deviation": self._deviation,
            "magic": 770077,
            "comment": f"close:{reason.value}"[:31],
            "type_filling": mt5.ORDER_FILLING_IOC,
            "type_time": mt5.ORDER_TIME_GTC,
        }
        result = mt5.order_send(request)
        if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
            log.error("Échec clôture position %s: %s", position.broker_ticket,
                      mt5.last_error() if result is None else result.retcode)
            return None
        points = (result.price - position.entry_price) / self._spec.point * position.side.sign
        pnl = round(points * self._spec.point_value_per_lot * position.volume, 2)
        return Trade(
            side=position.side,
            volume=position.volume,
            entry_price=position.entry_price,
            exit_price=result.price,
            open_time=position.open_time,
            close_time=tick.time,
            pnl=pnl,
            strategy=position.strategy,
            reason=reason,
        )
