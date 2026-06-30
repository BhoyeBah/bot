"""Modèles de données du domaine (dataclasses immuables ou légères).

Ces structures circulent entre les modules : Data → Strategy → Risk →
Execution → Portfolio (CDC §9).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .enums import CloseReason, OrderStatus, OrderType, Side


def _uid() -> str:
    return uuid.uuid4().hex[:12]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True, slots=True)
class Candle:
    """Bougie OHLCV."""

    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    spread_points: float = 0.0


@dataclass(frozen=True, slots=True)
class Tick:
    time: datetime
    bid: float
    ask: float

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def spread(self) -> float:
        return self.ask - self.bid


@dataclass(frozen=True, slots=True)
class SymbolSpec:
    """Spécifications de contrat du symbole.

    En live ces valeurs proviennent de `symbol_info()` du terminal MT5 et ne
    sont JAMAIS codées en dur (CDC §7.2 / §11.1).
    """

    symbol: str
    contract_size: float
    point: float
    digits: int
    volume_min: float
    volume_max: float
    volume_step: float
    point_value_per_lot: float

    def round_volume(self, volume: float) -> float:
        """Aligne un volume sur le pas autorisé et les bornes du broker."""
        steps = round(volume / self.volume_step)
        v = steps * self.volume_step
        v = max(self.volume_min, min(self.volume_max, v))
        # Évite les artefacts de virgule flottante (ex. 0.30000000004).
        return round(v, 8)

    def round_price(self, price: float) -> float:
        return round(price, self.digits)


@dataclass(frozen=True, slots=True)
class Signal:
    """Signal normalisé produit par une stratégie (CDC §6).

    `confidence` ∈ [0, 1] : score de confiance transmis au Risk Manager.
    """

    strategy: str
    side: Side
    confidence: float
    time: datetime
    price: float
    reason: str = ""
    meta: dict = field(default_factory=dict)

    @property
    def is_actionable(self) -> bool:
        return self.side is not Side.HOLD and self.confidence > 0.0


@dataclass(slots=True)
class Order:
    side: Side
    volume: float
    type: OrderType = OrderType.MARKET
    price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    strategy: str = ""
    comment: str = ""
    id: str = field(default_factory=_uid)
    status: OrderStatus = OrderStatus.PENDING
    created_at: datetime = field(default_factory=utcnow)


@dataclass(slots=True)
class Position:
    side: Side
    volume: float
    entry_price: float
    stop_loss: float
    take_profit: float
    open_time: datetime
    strategy: str = ""
    id: str = field(default_factory=_uid)
    broker_ticket: int | None = None

    def unrealized_pnl(self, price: float, point_value_per_lot: float, point: float) -> float:
        """P&L latent en devise du compte au prix `price` donné."""
        points = (price - self.entry_price) / point * self.side.sign
        return points * point_value_per_lot * self.volume


@dataclass(slots=True)
class Trade:
    """Trade clôturé — unité du journal d'audit et des métriques."""

    side: Side
    volume: float
    entry_price: float
    exit_price: float
    open_time: datetime
    close_time: datetime
    pnl: float
    strategy: str = ""
    reason: CloseReason = CloseReason.SIGNAL
    id: str = field(default_factory=_uid)

    @property
    def is_win(self) -> bool:
        return self.pnl > 0
