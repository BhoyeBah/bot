"""Moteur de trading principal — orchestrateur (CDC §9 : Scheduler / Event Bus).

Relie le flux de données, le moteur de stratégies, le Risk Manager,
l'exécution, le portefeuille et les notifications. Tourne en boucle pendant les
heures de marché et se synchronise périodiquement avec l'état du compte.

Conçu pour fonctionner de façon autonome (sans intervention humaine) : toutes
les décisions sont déterministes et passent par le Risk Manager. Le kill switch
(manuel via API, ou automatique sur drawdown) stoppe toute nouvelle entrée.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from .brokers.base import Broker
from .brokers.paper_broker import PaperBroker
from .config import Config
from .data.feed import MarketDataFeed
from .data.simulated_feed import SimulatedFeed
from .enums import Mode
from .execution import OrderExecutor
from .logging_setup import AuditLog, get_logger
from .models import Candle, Tick, Trade
from .news import NewsFilter
from .notifications import Notifier
from .portfolio import PortfolioTracker
from .risk import KillSwitch, RiskManager
from .backtest.engine import aggregate_signals
from .strategies import build_strategies

log = get_logger("engine")


@dataclass
class EngineState:
    running: bool = False
    last_bar_time: Any = None
    last_signal: dict | None = None
    iterations: int = 0
    errors: int = 0
    started_at: Any = None
    extra: dict = field(default_factory=dict)


class TradingEngine:
    def __init__(
        self,
        config: Config,
        feed: MarketDataFeed,
        broker: Broker,
        kill_switch: KillSwitch | None = None,
    ):
        self.config = config
        self.feed = feed
        self.broker = broker
        self.spec = broker.symbol_spec()

        self.audit = AuditLog(config.logging.get("audit_file"))
        self.kill = kill_switch or KillSwitch()
        self.notifier = Notifier(config.notifications)
        self.strategies = build_strategies(config)
        self.weights = {s.name: s.weight for s in self.strategies}
        news_cfg = config.news
        self.news = NewsFilter(
            events=news_cfg.get("high_impact_events", []),
            block_before_min=int(news_cfg.get("block_minutes_before", 15)),
            block_after_min=int(news_cfg.get("block_minutes_after", 15)),
            enabled=bool(news_cfg.get("enabled", True)),
        )
        self.risk = RiskManager(config.risk, self.spec, self.kill, self.news, self.audit)
        self.executor = OrderExecutor(broker, self.audit)
        self.portfolio = PortfolioTracker(initial_balance=config.initial_balance)

        self.state = EngineState()
        self._stop = threading.Event()
        self._lookback = max((s.min_bars for s in self.strategies), default=200) + 50

    # --- Cycle de vie ---
    def stop(self) -> None:
        self._stop.set()

    def engage_kill_switch(self, reason: str = "manuel") -> None:
        self.kill.engage(reason)
        self.notifier.send("Kill switch activé", reason, level="CRITICAL")
        self.audit.record("kill_switch_manual", reason=reason)

    def run(self, max_iterations: int | None = None) -> None:
        """Boucle principale. S'arrête sur stop(), fin de données ou limite."""
        import datetime as _dt

        self.state.running = True
        self.state.started_at = _dt.datetime.now(_dt.timezone.utc)
        self.notifier.send("Démarrage", f"GoldBot {self.config.mode.value} sur {self.config.symbol}")
        log.info("Moteur démarré (mode=%s, %d stratégies).",
                 self.config.mode.value, len(self.strategies))
        simulated = isinstance(self.feed, SimulatedFeed)
        self._stop.clear()
        ran = 0  # itérations de CET appel (max_iterations est relatif à l'appel)
        try:
            while not self._stop.is_set():
                if max_iterations is not None and ran >= max_iterations:
                    break
                advanced = self._tick_once(simulated)
                self.state.iterations += 1
                ran += 1
                if simulated:
                    if not advanced:
                        log.info("Fin des données simulées.")
                        break
                else:
                    time.sleep(self.config.loop_interval_seconds)
        finally:
            self.state.running = False
            self.notifier.send("Arrêt", "Moteur stoppé.", level="WARNING")
            log.info("Moteur arrêté. %s", self.portfolio.summary())

    # --- Une itération ---
    def _tick_once(self, simulated: bool) -> bool:
        try:
            if simulated:
                advanced = self.feed.advance()  # type: ignore[attr-defined]
            else:
                advanced = True
            window = self.feed.history(self.config.timeframe, self._lookback)
            if window.empty:
                return advanced
            tick = self.feed.current_tick()
            bar_time = window.index[-1]

            # N'agir qu'à la clôture d'une nouvelle barre (évite le sur-trading).
            new_bar = bar_time != self.state.last_bar_time
            self.state.last_bar_time = bar_time

            # 1) Application des SL/TP.
            closed = self._apply_sl_tp(window, tick, simulated)
            for t in closed:
                self._on_trade_closed(t)

            # 2) Mise à jour équity / drawdown / kill switch.
            account = self.broker.account()
            self.risk.update_equity(account.equity, tick.time)
            self.portfolio.mark_equity(tick.time, account.equity)
            if self.kill.engaged:
                self._flatten(tick, simulated)

            # 3) Décision uniquement sur nouvelle barre.
            if new_bar and not self.kill.engaged:
                self._decide(window, tick, account)

            self.state.extra = {
                "balance": account.balance,
                "equity": account.equity,
                "open_positions": len(account.open_positions),
                "kill_switch": self.kill.to_dict(),
                "daily_halt": self.risk.daily_halt,
            }
            return advanced
        except Exception as exc:  # pragma: no cover - robustesse runtime
            self.state.errors += 1
            log.exception("Erreur dans la boucle: %s", exc)
            self.notifier.send("Erreur moteur", str(exc), level="ERROR")
            return True

    def _apply_sl_tp(self, window: pd.DataFrame, tick: Tick, simulated: bool) -> list[Trade]:
        if simulated and isinstance(self.broker, PaperBroker):
            row = window.iloc[-1]
            candle = Candle(
                time=window.index[-1].to_pydatetime(),
                open=float(row["open"]), high=float(row["high"]),
                low=float(row["low"]), close=float(row["close"]),
                volume=float(row.get("volume", 0.0)),
            )
            return self.broker.process_bar(candle)
        return self.broker.sync(tick)

    def _decide(self, window: pd.DataFrame, tick: Tick, account) -> None:
        signals = [s.generate(window) for s in self.strategies if len(window) >= s.min_bars]
        chosen = aggregate_signals(signals, self.weights)
        if chosen is None:
            return
        self.state.last_signal = {
            "strategy": chosen.strategy, "side": chosen.side.value,
            "confidence": chosen.confidence, "reason": chosen.reason,
        }
        self.audit.record("signal", **self.state.last_signal, time=str(chosen.time))
        decision = self.risk.evaluate(chosen, window, account, tick)
        if not decision.approved or decision.order is None:
            log.debug("Signal %s rejeté: %s", chosen.strategy, decision.reason)
            return
        result = self.executor.execute(decision.order, tick)
        if result.ok:
            self.notifier.send(
                "Ordre exécuté",
                f"{decision.order.side.value} {decision.order.volume} {self.config.symbol} "
                f"@ {result.position.entry_price if result.position else '?'} "
                f"SL={decision.order.stop_loss} TP={decision.order.take_profit} "
                f"[{decision.order.strategy}]",
            )

    def _flatten(self, tick: Tick, simulated: bool) -> None:
        from .enums import CloseReason
        for pos in self.broker.positions():
            t = self.executor.close(pos, tick, CloseReason.KILL_SWITCH)
            if t:
                self._on_trade_closed(t)

    def _on_trade_closed(self, trade: Trade) -> None:
        self.portfolio.record_trade(trade)
        self.audit.record(
            "trade", strategy=trade.strategy, side=trade.side.value,
            pnl=trade.pnl, reason=trade.reason.value,
        )
        emoji = "✅" if trade.is_win else "❌"
        self.notifier.send(
            "Trade clôturé",
            f"{emoji} {trade.strategy} {trade.side.value} pnl={trade.pnl} ({trade.reason.value})",
        )


def build_engine(config: Config) -> TradingEngine:
    """Assemble le moteur selon le mode (paper/live) — fabrique principale."""
    if config.mode is Mode.LIVE:
        from .data.mt5_feed import MT5Feed
        from .brokers.mt5_broker import MT5Broker

        feed: MarketDataFeed = MT5Feed(
            symbol=config.symbol,
            login=config.broker.login,
            password=config.broker.password,
            server=config.broker.server,
            terminal_path=config.broker.terminal_path,
        )
        feed.connect()
        spec = feed.symbol_spec()  # spécifications dynamiques du broker (§7.2)
        broker: Broker = MT5Broker(config.symbol, spec)
        log.info("Mode LIVE: broker XM/MT5 connecté. Spec=%s", spec)
    else:
        spec = config.fallback_symbol_spec()
        # Flux continu : le service paper tourne en permanence (VPS 24/7).
        feed = SimulatedFeed(spec, bars=8000, timeframe=config.timeframe, continuous=True)
        broker = PaperBroker(spec, initial_balance=config.initial_balance)
        log.info("Mode PAPER: flux simulé continu + paper broker.")
    return TradingEngine(config, feed, broker)
