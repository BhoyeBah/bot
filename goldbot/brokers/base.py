"""Interface broker commune.

Le moteur d'exécution dialogue uniquement avec cette interface : le paper
broker (simulation) et le broker MT5 (réel) sont interchangeables (CDC §9 :
Execution Service découplé).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..enums import CloseReason, OrderStatus
from ..models import Order, Position, SymbolSpec, Tick, Trade


@dataclass(slots=True)
class AccountState:
    balance: float
    equity: float
    open_positions: list[Position] = field(default_factory=list)


@dataclass(slots=True)
class OrderResult:
    status: OrderStatus
    order: Order
    position: Position | None = None
    error: str = ""
    retries: int = 0

    @property
    def ok(self) -> bool:
        return self.status is OrderStatus.FILLED


class Broker(ABC):
    @abstractmethod
    def symbol_spec(self) -> SymbolSpec: ...

    @abstractmethod
    def account(self) -> AccountState: ...

    @abstractmethod
    def positions(self) -> list[Position]: ...

    @abstractmethod
    def send_order(self, order: Order, tick: Tick) -> OrderResult: ...

    @abstractmethod
    def close_position(
        self, position: Position, tick: Tick, reason: CloseReason
    ) -> Trade | None: ...

    def sync(self, tick: Tick) -> list[Trade]:  # noqa: B027 - hook optionnel
        """Réconcilie l'état interne et applique SL/TP. Renvoie les trades clos."""
        return []
