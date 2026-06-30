"""Moteur de backtesting (CDC §8).

Rejoue l'historique barre par barre en réutilisant EXACTEMENT les mêmes
composants que le live : stratégies, Risk Manager, PaperBroker. Cette
cohérence évite les écarts backtest/réel. Prend en compte spread, slippage et
SL/TP intra-barre.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ..brokers.paper_broker import PaperBroker
from ..enums import CloseReason, Side
from ..logging_setup import AuditLog, get_logger
from ..models import Candle, Signal, SymbolSpec, Tick, Trade
from ..news import NewsFilter
from ..risk import KillSwitch, RiskManager
from ..strategies.base import Strategy
from .metrics import compute_metrics, validates

log = get_logger("backtest")


@dataclass
class BacktestResult:
    metrics: dict
    trades: list[Trade]
    equity_curve: list[tuple] = field(default_factory=list)
    validation_ok: bool = False
    validation_reasons: list[str] = field(default_factory=list)

    def to_dataframe(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "open_time": t.open_time,
                    "close_time": t.close_time,
                    "strategy": t.strategy,
                    "side": t.side.value,
                    "volume": t.volume,
                    "entry": t.entry_price,
                    "exit": t.exit_price,
                    "pnl": t.pnl,
                    "reason": t.reason.value,
                }
                for t in self.trades
            ]
        )


def aggregate_signals(signals: list[Signal], weights: dict[str, float]) -> Signal | None:
    """Sélectionne le meilleur signal actionnable (poids × confiance).

    En cas de signaux opposés, le score net départage ; un désaccord total
    (score ≈ 0) renvoie None (pas d'entrée).
    """
    actionable = [s for s in signals if s.is_actionable]
    if not actionable:
        return None
    score: dict[Side, float] = {Side.BUY: 0.0, Side.SELL: 0.0}
    best: dict[Side, Signal] = {}
    for s in actionable:
        w = weights.get(s.strategy, 1.0)
        score[s.side] += w * s.confidence
        if s.side not in best or s.confidence > best[s.side].confidence:
            best[s.side] = s
    if score[Side.BUY] == score[Side.SELL]:
        return None
    winner = Side.BUY if score[Side.BUY] > score[Side.SELL] else Side.SELL
    return best[winner]


class BacktestEngine:
    def __init__(
        self,
        spec: SymbolSpec,
        strategies: list[Strategy],
        risk_config: dict,
        initial_balance: float = 10_000.0,
        news_filter: NewsFilter | None = None,
        validation_criteria: dict | None = None,
    ):
        self.spec = spec
        self.strategies = strategies
        self.risk_config = risk_config
        self.initial_balance = initial_balance
        self.news_filter = news_filter
        self.validation_criteria = validation_criteria or {}
        self.weights = {s.name: s.weight for s in strategies}
        self._lookback = max((s.min_bars for s in strategies), default=200) + 50

    def run(self, df: pd.DataFrame) -> BacktestResult:
        if not isinstance(df.index, pd.DatetimeIndex):
            raise ValueError("Le DataFrame doit être indexé par un DatetimeIndex (time).")
        df = df.sort_index()

        broker = PaperBroker(self.spec, self.initial_balance, slippage_points=2.0)
        kill = KillSwitch()
        risk = RiskManager(self.risk_config, self.spec, kill, self.news_filter, AuditLog(None))

        trades: list[Trade] = []
        equity_curve: list[tuple] = []
        start = min(self._lookback, len(df) - 1)

        for i in range(start, len(df)):
            window = df.iloc[max(0, i - self._lookback) : i + 1]
            row = df.iloc[i]
            ts = df.index[i].to_pydatetime()
            candle = Candle(
                time=ts, open=float(row["open"]), high=float(row["high"]),
                low=float(row["low"]), close=float(row["close"]),
                volume=float(row.get("volume", 0.0)),
                spread_points=float(row.get("spread_points", 0.0)),
            )

            # 1) Application des SL/TP intra-barre sur les positions ouvertes.
            trades.extend(broker.process_bar(candle))

            # 2) Mise à jour drawdown / kill switch.
            account = broker.account()
            risk.update_equity(account.equity, ts)
            equity_curve.append((ts, account.equity))

            # 3) Génération + agrégation des signaux.
            signals = [s.generate(window) for s in self.strategies if len(window) >= s.min_bars]
            decision_signal = aggregate_signals(signals, self.weights)
            if decision_signal is None:
                continue

            # 4) Validation par le Risk Manager puis exécution.
            spread = float(row.get("spread_points", 0.0)) * self.spec.point
            half = spread / 2.0
            mid = float(row["close"])
            tick = Tick(time=ts, bid=mid - half, ask=mid + half)
            account = broker.account()
            verdict = risk.evaluate(decision_signal, window, account, tick)
            if verdict.approved and verdict.order is not None:
                broker.send_order(verdict.order, tick)

        # Clôture des positions résiduelles en fin de données.
        last_ts = df.index[-1].to_pydatetime()
        last_mid = float(df.iloc[-1]["close"])
        final_tick = Tick(time=last_ts, bid=last_mid, ask=last_mid)
        for pos in broker.positions():
            t = broker.close_position(pos, final_tick, CloseReason.END_OF_DATA)
            if t:
                trades.append(t)
        equity_curve.append((last_ts, broker.account().equity))

        metrics = compute_metrics(trades, equity_curve, self.initial_balance)
        ok, reasons = validates(metrics, self.validation_criteria)
        log.info("Backtest terminé: %d trades, PF=%s, MaxDD=%.2f%%, rendement=%.2f%%",
                 metrics["trades"], metrics["profit_factor"],
                 metrics["max_drawdown_pct"], metrics["total_return_pct"])
        return BacktestResult(
            metrics=metrics, trades=trades, equity_curve=equity_curve,
            validation_ok=ok, validation_reasons=reasons,
        )
