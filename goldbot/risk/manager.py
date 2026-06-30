"""Risk Manager — composant critique et non contournable (CDC §7).

Aucun ordre ne peut être envoyé au broker sans validation préalable par ce
module. Il réalise :
  - le dimensionnement de position (position sizing) basé sur le risque et l'ATR
    en utilisant les spécifications de contrat dynamiques du symbole (§7.2) ;
  - la pose obligatoire d'un stop-loss et d'un take-profit sur chaque entrée ;
  - le filtre de spread, l'évitement des news, la limite de positions ;
  - le contrôle des drawdowns journalier et global (arrêt automatique) ;
  - le kill switch.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from ..brokers.base import AccountState
from ..enums import Side
from ..indicators import atr
from ..logging_setup import AuditLog, get_logger
from ..models import Order, Signal, SymbolSpec, Tick
from ..news import NewsFilter
from .kill_switch import KillSwitch

log = get_logger("risk")


@dataclass(slots=True)
class RiskDecision:
    approved: bool
    order: Order | None = None
    reason: str = ""


class RiskManager:
    def __init__(
        self,
        config_risk: dict[str, Any],
        spec: SymbolSpec,
        kill_switch: KillSwitch,
        news_filter: NewsFilter | None = None,
        audit: AuditLog | None = None,
    ):
        r = config_risk
        self.spec = spec
        self.kill = kill_switch
        self.news = news_filter
        self.audit = audit or AuditLog(None)

        self.risk_per_trade_pct = float(r.get("risk_per_trade_pct", 1.0))
        self.max_open_positions = int(r.get("max_open_positions", 3))
        self.max_daily_dd_pct = float(r.get("max_daily_drawdown_pct", 5.0))
        self.max_global_dd_pct = float(r.get("max_global_drawdown_pct", 15.0))
        self.max_spread_points = float(r.get("max_spread_points", 50))
        self.atr_period = int(r.get("atr_period", 14))
        self.atr_stop_mult = float(r.get("atr_stop_multiplier", 2.0))
        self.tp_rr = float(r.get("take_profit_rr", 1.5))
        self.min_lot = float(r.get("min_lot", spec.volume_min))
        self.max_lot = float(r.get("max_lot", spec.volume_max))

        # Suivi des drawdowns.
        self._peak_equity: float | None = None
        self._day: datetime | None = None
        self._day_start_equity: float = 0.0
        self._daily_halt = False

    # --- Suivi de l'équity / drawdowns (CDC §7.1) ---
    def update_equity(self, equity: float, now: datetime) -> None:
        if self._peak_equity is None:
            self._peak_equity = equity
            self._day_start_equity = equity
            self._day = now.date()
        # Réinitialisation journalière.
        if self._day != now.date():
            self._day = now.date()
            self._day_start_equity = equity
            self._daily_halt = False
            log.info("Nouvelle journée de trading — drawdown journalier réarmé.")
        self._peak_equity = max(self._peak_equity, equity)

        # Drawdown global -> kill switch.
        global_dd = (self._peak_equity - equity) / self._peak_equity * 100
        if global_dd >= self.max_global_dd_pct and not self.kill.engaged:
            self.kill.engage(f"Drawdown global {global_dd:.1f}% ≥ {self.max_global_dd_pct}%")
            self.audit.record("kill_switch", reason=self.kill.reason, equity=equity)
            log.error("KILL SWITCH: %s", self.kill.reason)

        # Drawdown journalier -> arrêt de la journée.
        daily_dd = (self._day_start_equity - equity) / self._day_start_equity * 100
        if daily_dd >= self.max_daily_dd_pct and not self._daily_halt:
            self._daily_halt = True
            self.audit.record("daily_halt", daily_dd=round(daily_dd, 2), equity=equity)
            log.warning("Arrêt journalier: drawdown %.1f%% ≥ %s%%", daily_dd, self.max_daily_dd_pct)

    @property
    def daily_halt(self) -> bool:
        return self._daily_halt

    # --- Décision sur un signal (CDC §7) ---
    def evaluate(
        self, signal: Signal, df: pd.DataFrame, account: AccountState, tick: Tick
    ) -> RiskDecision:
        now = tick.time if tick.time.tzinfo else tick.time.replace(tzinfo=timezone.utc)

        if not signal.is_actionable:
            return RiskDecision(False, reason="signal HOLD")
        if self.kill.engaged:
            return RiskDecision(False, reason=f"kill switch actif: {self.kill.reason}")
        if self._daily_halt:
            return RiskDecision(False, reason="arrêt journalier (drawdown atteint)")
        if len(account.open_positions) >= self.max_open_positions:
            return RiskDecision(False, reason="nombre max de positions atteint")

        # Filtre de spread (CDC §7.1).
        spread_points = tick.spread / self.spec.point
        if spread_points > self.max_spread_points:
            return RiskDecision(
                False, reason=f"spread {spread_points:.0f}pts > {self.max_spread_points:.0f}pts"
            )

        # Évitement des annonces macro.
        if self.news and self.news.is_blocked(now):
            return RiskDecision(False, reason="fenêtre d'annonce macro (news avoidance)")

        # Distance de stop basée sur l'ATR (volatilité courante).
        atr_series = atr(df, self.atr_period)
        atr_val = float(atr_series.iloc[-1]) if not pd.isna(atr_series.iloc[-1]) else 0.0
        if atr_val <= 0:
            return RiskDecision(False, reason="ATR indisponible — risque non quantifiable")

        entry = tick.ask if signal.side is Side.BUY else tick.bid
        stop_distance = self.atr_stop_mult * atr_val
        if stop_distance <= 0:
            return RiskDecision(False, reason="distance de stop nulle")

        if signal.side is Side.BUY:
            stop_loss = entry - stop_distance
            take_profit = entry + self.tp_rr * stop_distance
        else:
            stop_loss = entry + stop_distance
            take_profit = entry - self.tp_rr * stop_distance

        volume = self._position_size(account.balance, stop_distance, signal.confidence)
        if volume < self.min_lot:
            return RiskDecision(False, reason="taille calculée < lot minimum")

        order = Order(
            side=signal.side,
            volume=volume,
            stop_loss=self.spec.round_price(stop_loss),
            take_profit=self.spec.round_price(take_profit),
            strategy=signal.strategy,
            comment=signal.reason[:31],
        )
        self.audit.record(
            "risk_approved",
            strategy=signal.strategy,
            side=signal.side.value,
            volume=volume,
            entry=round(entry, 2),
            sl=order.stop_loss,
            tp=order.take_profit,
            atr=round(atr_val, 3),
            confidence=signal.confidence,
        )
        return RiskDecision(True, order=order, reason="approuvé")

    def _position_size(self, balance: float, stop_distance: float, confidence: float) -> float:
        """Position sizing (CDC §7.2).

        Taille (lots) = (Capital × % risque) /
                        (Distance SL en points × valeur du point par lot)
        La confiance du signal module linéairement le risque effectif.
        """
        risk_amount = balance * (self.risk_per_trade_pct / 100.0) * max(0.1, min(confidence, 1.0))
        stop_points = stop_distance / self.spec.point
        denom = stop_points * self.spec.point_value_per_lot
        if denom <= 0:
            return 0.0
        raw = risk_amount / denom
        volume = self.spec.round_volume(raw)
        return max(self.min_lot, min(self.max_lot, volume))
