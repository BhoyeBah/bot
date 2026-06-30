"""Chargement et validation de la configuration (YAML + variables d'env).

La config fonctionnelle vient de `config/config.yaml`. Les secrets et le mode
viennent de l'environnement / `.env` (CDC §13 : pas de secret dans le dépôt).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .enums import Mode
from .models import SymbolSpec

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config" / "config.yaml"


def _load_dotenv(path: Path) -> None:
    """Charge un fichier .env minimal dans os.environ (sans écraser l'existant)."""
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


@dataclass
class BrokerCredentials:
    login: int | None
    password: str | None
    server: str | None
    terminal_path: str | None


@dataclass
class NotificationConfig:
    telegram_token: str | None
    telegram_chat_id: str | None
    smtp_host: str | None
    smtp_port: int
    smtp_user: str | None
    smtp_password: str | None
    alert_email_to: str | None


class Config:
    """Conteneur de configuration résolu et validé."""

    def __init__(self, data: dict[str, Any], env: dict[str, str]):
        self._data = data
        self._env = env

        self.mode = Mode(env.get("GOLDBOT_MODE", "paper").lower())
        self.symbol: str = env.get("GOLDBOT_SYMBOL", data.get("symbol", "XAUUSD"))
        self.timeframe: str = data.get("timeframe", "M15")
        self.loop_interval_seconds: float = float(data.get("loop_interval_seconds", 5))
        self.initial_balance: float = float(env.get("GOLDBOT_INITIAL_BALANCE", 10000))

        self.risk: dict[str, Any] = data.get("risk", {})
        self.news: dict[str, Any] = data.get("news", {})
        self.sessions: dict[str, Any] = data.get("sessions", {})
        self.strategies: dict[str, Any] = data.get("strategies", {})
        self.macro_filter: dict[str, Any] = data.get("macro_filter", {})
        self.validation: dict[str, Any] = data.get("validation", {})
        self.logging: dict[str, Any] = data.get("logging", {})

        self.broker = BrokerCredentials(
            login=int(env["GOLDBOT_MT5_LOGIN"]) if env.get("GOLDBOT_MT5_LOGIN") else None,
            password=env.get("GOLDBOT_MT5_PASSWORD") or None,
            server=env.get("GOLDBOT_MT5_SERVER") or None,
            terminal_path=env.get("GOLDBOT_MT5_TERMINAL_PATH") or None,
        )
        self.notifications = NotificationConfig(
            telegram_token=env.get("GOLDBOT_TELEGRAM_BOT_TOKEN") or None,
            telegram_chat_id=env.get("GOLDBOT_TELEGRAM_CHAT_ID") or None,
            smtp_host=env.get("GOLDBOT_SMTP_HOST") or None,
            smtp_port=int(env.get("GOLDBOT_SMTP_PORT", 587)),
            smtp_user=env.get("GOLDBOT_SMTP_USER") or None,
            smtp_password=env.get("GOLDBOT_SMTP_PASSWORD") or None,
            alert_email_to=env.get("GOLDBOT_ALERT_EMAIL_TO") or None,
        )
        self.api_host = env.get("GOLDBOT_API_HOST", "0.0.0.0")
        self.api_port = int(env.get("GOLDBOT_API_PORT", 8000))
        self.api_token = env.get("GOLDBOT_API_TOKEN", "change-me")

        self._validate()

    def _validate(self) -> None:
        if self.mode is Mode.LIVE and not (self.broker.login and self.broker.password):
            raise ValueError(
                "Mode live demandé mais identifiants MT5 absents. "
                "Renseignez GOLDBOT_MT5_LOGIN / GOLDBOT_MT5_PASSWORD dans .env."
            )
        r = self.risk
        if not (0 < float(r.get("risk_per_trade_pct", 1)) <= 5):
            raise ValueError("risk.risk_per_trade_pct doit être dans ]0, 5].")
        if float(r.get("max_daily_drawdown_pct", 5)) <= 0:
            raise ValueError("risk.max_daily_drawdown_pct doit être > 0.")

    def fallback_symbol_spec(self) -> SymbolSpec:
        """Spécifications de contrat de secours (paper/backtest).

        En live, le broker MT5 fournit la version dynamique faisant autorité.
        """
        c = self._data.get("contract", {})
        return SymbolSpec(
            symbol=self.symbol,
            contract_size=float(c.get("contract_size", 100)),
            point=float(c.get("point", 0.01)),
            digits=int(c.get("digits", 2)),
            volume_min=float(c.get("volume_min", 0.01)),
            volume_max=float(c.get("volume_max", 50.0)),
            volume_step=float(c.get("volume_step", 0.01)),
            point_value_per_lot=float(c.get("point_value_per_lot", 1.0)),
        )

    @property
    def raw(self) -> dict[str, Any]:
        return self._data


def load_config(path: str | Path | None = None) -> Config:
    """Charge la configuration depuis le YAML + l'environnement."""
    _load_dotenv(ROOT / ".env")
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    data: dict[str, Any] = {}
    if cfg_path.exists():
        data = yaml.safe_load(cfg_path.read_text()) or {}
    return Config(data, dict(os.environ))
