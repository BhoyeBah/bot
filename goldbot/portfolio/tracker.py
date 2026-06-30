"""Suivi du portefeuille et des performances (CDC §5.1 — Portfolio Tracker).

Agrège les trades clos, la courbe d'équity et les statistiques live, par
stratégie et au global. Sert le dashboard et les rapports.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..models import Trade


@dataclass
class PortfolioTracker:
    initial_balance: float
    trades: list[Trade] = field(default_factory=list)
    equity_curve: list[tuple[datetime, float]] = field(default_factory=list)
    _peak: float = 0.0
    _max_dd: float = 0.0

    def __post_init__(self) -> None:
        self._peak = self.initial_balance

    def record_trade(self, trade: Trade) -> None:
        self.trades.append(trade)

    def mark_equity(self, when: datetime, equity: float) -> None:
        self.equity_curve.append((when, equity))
        self._peak = max(self._peak, equity)
        dd = (self._peak - equity) / self._peak * 100 if self._peak else 0.0
        self._max_dd = max(self._max_dd, dd)

    # --- Statistiques live ---
    @property
    def realized_pnl(self) -> float:
        return round(sum(t.pnl for t in self.trades), 2)

    @property
    def wins(self) -> int:
        return sum(1 for t in self.trades if t.is_win)

    @property
    def losses(self) -> int:
        return sum(1 for t in self.trades if not t.is_win)

    @property
    def win_rate(self) -> float:
        return round(self.wins / len(self.trades) * 100, 2) if self.trades else 0.0

    @property
    def profit_factor(self) -> float:
        gains = sum(t.pnl for t in self.trades if t.pnl > 0)
        losses = abs(sum(t.pnl for t in self.trades if t.pnl < 0))
        if losses == 0:
            return float("inf") if gains > 0 else 0.0
        return round(gains / losses, 3)

    @property
    def max_drawdown_pct(self) -> float:
        return round(self._max_dd, 2)

    def by_strategy(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for t in self.trades:
            s = out.setdefault(t.strategy or "?", {"trades": 0, "pnl": 0.0, "wins": 0})
            s["trades"] += 1
            s["pnl"] = round(s["pnl"] + t.pnl, 2)
            s["wins"] += int(t.is_win)
        for s in out.values():
            s["win_rate"] = round(s["wins"] / s["trades"] * 100, 2) if s["trades"] else 0.0
        return out

    def summary(self) -> dict:
        return {
            "initial_balance": self.initial_balance,
            "realized_pnl": self.realized_pnl,
            "trades": len(self.trades),
            "wins": self.wins,
            "losses": self.losses,
            "win_rate": self.win_rate,
            "profit_factor": self.profit_factor,
            "max_drawdown_pct": self.max_drawdown_pct,
            "by_strategy": self.by_strategy(),
        }
