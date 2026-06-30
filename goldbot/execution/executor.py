"""Service d'exécution des ordres (CDC §5.2.3 / §9).

Fine couche entre le moteur et le broker : applique une politique de nouvelle
tentative et journalise chaque envoi/confirmation dans l'audit trail.
"""
from __future__ import annotations

from ..brokers.base import Broker, OrderResult
from ..enums import CloseReason
from ..logging_setup import AuditLog, get_logger
from ..models import Order, Position, Tick, Trade

log = get_logger("execution")


class OrderExecutor:
    def __init__(self, broker: Broker, audit: AuditLog):
        self._broker = broker
        self._audit = audit

    def execute(self, order: Order, tick: Tick) -> OrderResult:
        result = self._broker.send_order(order, tick)
        self._audit.record(
            "order_executed",
            order_id=order.id,
            side=order.side.value,
            volume=order.volume,
            strategy=order.strategy,
            status=result.status.value,
            entry=result.position.entry_price if result.position else None,
            sl=order.stop_loss,
            tp=order.take_profit,
            retries=result.retries,
            error=result.error,
        )
        if not result.ok:
            log.error("Ordre rejeté: %s (%s)", order.id, result.error)
        return result

    def close(self, position: Position, tick: Tick, reason: CloseReason) -> Trade | None:
        trade = self._broker.close_position(position, tick, reason)
        if trade:
            self._audit.record(
                "position_closed",
                position_id=position.id,
                strategy=position.strategy,
                pnl=trade.pnl,
                reason=reason.value,
            )
        return trade
