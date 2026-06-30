"""Flux de données réel via le terminal MetaTrader 5 du broker XM.

À utiliser sur le VPS Windows où tournent le terminal MT5 et le package
`MetaTrader5`. Le package n'étant pas importable sous Linux, l'import est
paresseux : sur une plateforme non supportée, l'instanciation lève une erreur
explicite et le bot bascule sur le flux simulé (CDC §10 / §11.1).

Les spécifications du symbole (taille de contrat, valeur du point, spread,
volume min/max/step) sont lues dynamiquement via `symbol_info` — jamais codées
en dur (CDC §7.2 / §11.1).
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

import pandas as pd

from ..enums import Timeframe
from ..logging_setup import get_logger
from ..models import SymbolSpec, Tick
from .feed import MarketDataFeed

log = get_logger("data.mt5")


def _import_mt5():
    try:
        import MetaTrader5 as mt5  # type: ignore
    except Exception as exc:  # pragma: no cover - dépend de la plateforme
        raise RuntimeError(
            "Le package MetaTrader5 est indisponible (requiert Windows + terminal MT5). "
            "Utilisez le mode paper ou installez-le sur le VPS Windows."
        ) from exc
    return mt5


_TF_MAP = {
    "M1": "TIMEFRAME_M1",
    "M5": "TIMEFRAME_M5",
    "M15": "TIMEFRAME_M15",
    "M30": "TIMEFRAME_M30",
    "H1": "TIMEFRAME_H1",
    "H4": "TIMEFRAME_H4",
    "D1": "TIMEFRAME_D1",
}


class MT5Feed(MarketDataFeed):
    def __init__(
        self,
        symbol: str,
        login: int | None = None,
        password: str | None = None,
        server: str | None = None,
        terminal_path: str | None = None,
        max_reconnect: int = 5,
    ):
        self._mt5 = _import_mt5()
        self.symbol = symbol
        self._login = login
        self._password = password
        self._server = server
        self._terminal_path = terminal_path
        self._max_reconnect = max_reconnect
        self._connected = False

    # --- Connexion / reprise (CDC §5.2.1 / §11.1) ---
    def connect(self) -> None:
        mt5 = self._mt5
        kwargs: dict = {}
        if self._terminal_path:
            kwargs["path"] = self._terminal_path
        if self._login:
            kwargs.update(login=self._login, password=self._password, server=self._server)
        if not mt5.initialize(**kwargs):
            raise ConnectionError(f"Échec initialize() MT5: {mt5.last_error()}")
        if not mt5.symbol_select(self.symbol, True):
            raise ConnectionError(f"Symbole {self.symbol} indisponible chez le broker.")
        self._connected = True
        log.info("Connexion MT5 établie (%s).", self.symbol)

    def disconnect(self) -> None:
        if self._connected:
            self._mt5.shutdown()
            self._connected = False

    def _ensure_connected(self) -> None:
        """Reconnexion automatique avec backoff (CDC §11.1)."""
        if self._connected and self._mt5.terminal_info() is not None:
            return
        for attempt in range(1, self._max_reconnect + 1):
            try:
                self.disconnect()
                self.connect()
                return
            except Exception as exc:  # pragma: no cover - réseau
                wait = min(2**attempt, 30)
                log.warning("Reconnexion MT5 %d/%d échouée: %s. Retry %ds.",
                            attempt, self._max_reconnect, exc, wait)
                time.sleep(wait)
        raise ConnectionError("Reconnexion MT5 impossible après plusieurs tentatives.")

    def symbol_spec(self) -> SymbolSpec:
        self._ensure_connected()
        info = self._mt5.symbol_info(self.symbol)
        if info is None:
            raise ConnectionError(f"symbol_info({self.symbol}) a renvoyé None.")
        point = info.point
        # Valeur d'un point pour 1 lot = trade_tick_value ajusté du ratio
        # point/tick (robuste quelle que soit la cotation XM).
        tick_value = getattr(info, "trade_tick_value", 0.0) or 0.0
        tick_size = getattr(info, "trade_tick_size", point) or point
        point_value = tick_value * (point / tick_size) if tick_size else tick_value
        return SymbolSpec(
            symbol=self.symbol,
            contract_size=info.trade_contract_size,
            point=point,
            digits=info.digits,
            volume_min=info.volume_min,
            volume_max=info.volume_max,
            volume_step=info.volume_step,
            point_value_per_lot=point_value or info.trade_contract_size * point,
        )

    def history(self, timeframe: str, count: int) -> pd.DataFrame:
        self._ensure_connected()
        mt5 = self._mt5
        tf = getattr(mt5, _TF_MAP[Timeframe(timeframe).value])
        # On demande count+1 et on retire la bougie courante (non close).
        rates = mt5.copy_rates_from_pos(self.symbol, tf, 0, count + 1)
        if rates is None or len(rates) == 0:
            raise ConnectionError("Aucune donnée historique renvoyée par MT5.")
        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
        df = df.set_index("time").rename(columns={"tick_volume": "volume"})
        cols = ["open", "high", "low", "close", "volume"]
        if "spread" in df.columns:
            df = df.rename(columns={"spread": "spread_points"})
            cols.append("spread_points")
        return df[cols].iloc[:-1].tail(count)

    def current_tick(self) -> Tick:
        self._ensure_connected()
        t = self._mt5.symbol_info_tick(self.symbol)
        if t is None:
            raise ConnectionError("symbol_info_tick a renvoyé None.")
        return Tick(
            time=datetime.fromtimestamp(t.time, tz=timezone.utc),
            bid=t.bid,
            ask=t.ask,
        )
