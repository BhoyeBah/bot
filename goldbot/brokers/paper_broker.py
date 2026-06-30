"""Broker de simulation (paper trading) — pleinement fonctionnel.

Reproduit l'exécution d'ordres, l'application des stop-loss / take-profit, le
spread, le slippage et le suivi du solde/équity. Permet au bot de trader de
bout en bout sans terminal MT5 (CDC §3.1 : mode démo, §5.2.3, §16 paper
trading). Idempotence des ordres garantie via un cache d'IDs (CDC §12).
"""
from __future__ import annotations

from datetime import datetime

from ..enums import CloseReason, OrderStatus, OrderType, Side
from ..logging_setup import get_logger
from ..models import Candle, Order, Position, SymbolSpec, Tick, Trade
from .base import AccountState, Broker, OrderResult

log = get_logger("broker.paper")


class PaperBroker(Broker):
    def __init__(
        self,
        spec: SymbolSpec,
        initial_balance: float = 10_000.0,
        slippage_points: float = 2.0,
    ):
        self._spec = spec
        self._balance = float(initial_balance)
        self._slippage = slippage_points * spec.point
        self._positions: dict[str, Position] = {}
        self._processed_orders: set[str] = set()
        self._last_price: float = 0.0

    # --- Interface ---
    def symbol_spec(self) -> SymbolSpec:
        return self._spec

    def positions(self) -> list[Position]:
        return list(self._positions.values())

    def account(self) -> AccountState:
        equity = self._balance + sum(
            p.unrealized_pnl(self._last_price, self._spec.point_value_per_lot, self._spec.point)
            for p in self._positions.values()
        )
        return AccountState(
            balance=round(self._balance, 2),
            equity=round(equity, 2),
            open_positions=self.positions(),
        )

    def send_order(self, order: Order, tick: Tick) -> OrderResult:
        # Idempotence : un même ordre n'est jamais exécuté deux fois (CDC §12).
        if order.id in self._processed_orders:
            log.warning("Ordre %s déjà traité — ignoré (idempotence).", order.id)
            return OrderResult(OrderStatus.REJECTED, order, error="duplicate")
        self._processed_orders.add(order.id)

        if order.type is not OrderType.MARKET:
            # Phase 1 : seuls les ordres au marché sont exécutés par le paper broker.
            return OrderResult(OrderStatus.REJECTED, order, error="only market orders")

        spec = self._spec
        if order.side is Side.BUY:
            fill = tick.ask + self._slippage
        else:
            fill = tick.bid - self._slippage
        fill = spec.round_price(fill)
        self._last_price = fill

        pos = Position(
            side=order.side,
            volume=spec.round_volume(order.volume),
            entry_price=fill,
            stop_loss=spec.round_price(order.stop_loss) if order.stop_loss else 0.0,
            take_profit=spec.round_price(order.take_profit) if order.take_profit else 0.0,
            open_time=tick.time,
            strategy=order.strategy,
        )
        self._positions[pos.id] = pos
        order.status = OrderStatus.FILLED
        log.info(
            "OPEN %s %.2f lots @ %.2f SL=%.2f TP=%.2f [%s]",
            pos.side.value, pos.volume, pos.entry_price, pos.stop_loss, pos.take_profit,
            pos.strategy,
        )
        return OrderResult(OrderStatus.FILLED, order, position=pos)

    def close_position(
        self, position: Position, tick: Tick, reason: CloseReason
    ) -> Trade | None:
        if position.id not in self._positions:
            return None
        spec = self._spec
        # On clôture au prix opposé (BUY clôturé au bid, SELL à l'ask) + slippage.
        if position.side is Side.BUY:
            exit_price = tick.bid - self._slippage
        else:
            exit_price = tick.ask + self._slippage
        exit_price = spec.round_price(exit_price)
        return self._finalize(position, exit_price, tick.time, reason)

    # --- Spécifique paper : application intra-barre des SL/TP ---
    def process_bar(self, candle: Candle) -> list[Trade]:
        """Vérifie SL/TP avec le high/low de la barre (backtest réaliste).

        Convention conservatrice : si SL et TP sont tous deux touchés dans la
        même barre, on suppose que le SL est atteint en premier.
        """
        self._last_price = candle.close
        closed: list[Trade] = []
        for pos in list(self._positions.values()):
            hit = self._check_levels(pos, candle.high, candle.low)
            if hit is not None:
                price, reason = hit
                trade = self._finalize(pos, self._spec.round_price(price), candle.time, reason)
                if trade:
                    closed.append(trade)
        return closed

    def sync(self, tick: Tick) -> list[Trade]:
        """Application live des SL/TP à partir du tick courant."""
        self._last_price = tick.mid
        closed: list[Trade] = []
        for pos in list(self._positions.values()):
            price = tick.bid if pos.side is Side.BUY else tick.ask
            hit = self._check_levels(pos, price, price)
            if hit is not None:
                trade = self.close_position(
                    pos, tick, hit[1]
                )
                if trade:
                    closed.append(trade)
        return closed

    # --- Internes ---
    def _check_levels(
        self, pos: Position, high: float, low: float
    ) -> tuple[float, CloseReason] | None:
        if pos.side is Side.BUY:
            if pos.stop_loss and low <= pos.stop_loss:
                return pos.stop_loss, CloseReason.STOP_LOSS
            if pos.take_profit and high >= pos.take_profit:
                return pos.take_profit, CloseReason.TAKE_PROFIT
        else:
            if pos.stop_loss and high >= pos.stop_loss:
                return pos.stop_loss, CloseReason.STOP_LOSS
            if pos.take_profit and low <= pos.take_profit:
                return pos.take_profit, CloseReason.TAKE_PROFIT
        return None

    def _finalize(
        self, pos: Position, exit_price: float, when: datetime, reason: CloseReason
    ) -> Trade | None:
        if pos.id not in self._positions:
            return None
        spec = self._spec
        points = (exit_price - pos.entry_price) / spec.point * pos.side.sign
        pnl = round(points * spec.point_value_per_lot * pos.volume, 2)
        self._balance = round(self._balance + pnl, 2)
        del self._positions[pos.id]
        trade = Trade(
            side=pos.side,
            volume=pos.volume,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            open_time=pos.open_time,
            close_time=when,
            pnl=pnl,
            strategy=pos.strategy,
            reason=reason,
        )
        log.info(
            "CLOSE %s %.2f lots @ %.2f pnl=%.2f (%s) [%s]",
            pos.side.value, pos.volume, exit_price, pnl, reason.value, pos.strategy,
        )
        return trade

    @property
    def balance(self) -> float:
        return self._balance
