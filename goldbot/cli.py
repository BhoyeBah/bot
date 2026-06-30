"""Interface en ligne de commande de GoldBot.

Commandes :
  goldbot backtest [--bars N] [--data CSV]   Lance un backtest et un rapport.
  goldbot run [--max-iter N]                 Lance le moteur (paper ou live).
  goldbot serve                              Démarre l'API du dashboard.
  goldbot gendata --bars N --out FILE        Génère un CSV XAUUSD synthétique.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from .backtest import BacktestEngine
from .config import load_config
from .data.simulated_feed import generate_ohlc
from .engine import build_engine
from .logging_setup import setup_logging
from .news import NewsFilter
from .strategies import build_strategies


def _load_data(args, config) -> pd.DataFrame:
    if getattr(args, "data", None):
        df = pd.read_csv(args.data, index_col=0, parse_dates=True)
        df.index.name = "time"
        return df
    return generate_ohlc(args.bars, timeframe=config.timeframe, seed=args.seed)


def cmd_backtest(args) -> int:
    config = load_config(args.config)
    df = _load_data(args, config)
    strategies = build_strategies(config)
    news = NewsFilter(
        events=config.news.get("high_impact_events", []),
        block_before_min=int(config.news.get("block_minutes_before", 15)),
        block_after_min=int(config.news.get("block_minutes_after", 15)),
        enabled=bool(config.news.get("enabled", True)),
    )
    engine = BacktestEngine(
        spec=config.fallback_symbol_spec(),
        strategies=strategies,
        risk_config=config.risk,
        initial_balance=config.initial_balance,
        news_filter=news,
        validation_criteria=config.validation,
    )
    result = engine.run(df)
    print("\n=== Rapport de backtest (XAUUSD) ===")
    print(json.dumps(result.metrics, indent=2, default=str))
    print(f"\nValidation déploiement (CDC §8.2): "
          f"{'OK' if result.validation_ok else 'NON VALIDÉ'}")
    for r in result.validation_reasons:
        print(f"  - {r}")

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        result.to_dataframe().to_csv(out, index=False)
        print(f"\nTrades exportés -> {out}")
    return 0


def cmd_run(args) -> int:
    config = load_config(args.config)
    engine = build_engine(config)
    engine.run(max_iterations=args.max_iter)
    print(json.dumps(engine.portfolio.summary(), indent=2, default=str))
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    config = load_config(args.config)
    # On passe par l'app ASGI par défaut qui s'initialise au démarrage.
    uvicorn.run("goldbot.api.app:app", host=config.api_host, port=config.api_port)
    return 0


def cmd_gendata(args) -> int:
    config = load_config(args.config)
    df = generate_ohlc(args.bars, timeframe=config.timeframe, seed=args.seed)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out)
    print(f"{len(df)} bougies générées -> {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="goldbot", description="Bot de trading XAUUSD (XM/MT5)")
    p.add_argument("--config", default=None, help="Chemin du config.yaml")
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("backtest", help="Lancer un backtest")
    b.add_argument("--bars", type=int, default=5000)
    b.add_argument("--seed", type=int, default=42)
    b.add_argument("--data", default=None, help="CSV OHLC (sinon données synthétiques)")
    b.add_argument("--out", default=None, help="Export CSV des trades")
    b.set_defaults(func=cmd_backtest)

    r = sub.add_parser("run", help="Lancer le moteur de trading")
    r.add_argument("--max-iter", type=int, default=None, dest="max_iter")
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("serve", help="Démarrer l'API du dashboard")
    s.set_defaults(func=cmd_serve)

    g = sub.add_parser("gendata", help="Générer un CSV XAUUSD synthétique")
    g.add_argument("--bars", type=int, default=10000)
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--out", default="data/historical/XAUUSD.csv")
    g.set_defaults(func=cmd_gendata)
    return p


def main(argv: list[str] | None = None) -> int:
    setup_logging()
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
