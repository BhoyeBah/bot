"""Métriques de performance (CDC §8.2).

Rendement total/annualisé, Sharpe, Sortino, max drawdown, win rate, profit
factor, nombre de trades, espérance par trade.
"""
from __future__ import annotations

import math
from datetime import datetime

import numpy as np

from ..models import Trade

# Périodes de composition annuelle pour l'annualisation du Sharpe à partir
# d'une courbe d'équity échantillonnée par barre.
_BARS_PER_YEAR_DEFAULT = 35040  # ≈ M15 sur une année continue


def _annualization_factor(timestamps: list[datetime]) -> float:
    if len(timestamps) < 3:
        return math.sqrt(_BARS_PER_YEAR_DEFAULT)
    deltas = np.diff([t.timestamp() for t in timestamps])
    step = np.median(deltas)
    if step <= 0:
        return math.sqrt(_BARS_PER_YEAR_DEFAULT)
    bars_per_year = (365 * 24 * 3600) / step
    return math.sqrt(bars_per_year)


def compute_metrics(
    trades: list[Trade],
    equity_curve: list[tuple[datetime, float]],
    initial_balance: float,
) -> dict:
    n = len(trades)
    pnls = np.array([t.pnl for t in trades], dtype=float)
    gains = pnls[pnls > 0].sum()
    losses = abs(pnls[pnls < 0].sum())
    wins = int((pnls > 0).sum())

    final_equity = equity_curve[-1][1] if equity_curve else initial_balance
    total_return_pct = (final_equity - initial_balance) / initial_balance * 100

    # Rendements barre-à-barre pour Sharpe/Sortino.
    sharpe = sortino = 0.0
    annualized_return_pct = 0.0
    max_dd_pct = 0.0
    if len(equity_curve) >= 3:
        times = [t for t, _ in equity_curve]
        eq = np.array([e for _, e in equity_curve], dtype=float)
        rets = np.diff(eq) / eq[:-1]
        ann = _annualization_factor(times)
        if rets.std(ddof=1) > 0:
            sharpe = float(rets.mean() / rets.std(ddof=1) * ann)
        downside = rets[rets < 0]
        if downside.size > 1 and downside.std(ddof=1) > 0:
            sortino = float(rets.mean() / downside.std(ddof=1) * ann)

        # Max drawdown sur la courbe d'équity.
        running_max = np.maximum.accumulate(eq)
        dd = (running_max - eq) / running_max
        max_dd_pct = float(dd.max() * 100)

        years = (times[-1].timestamp() - times[0].timestamp()) / (365 * 24 * 3600)
        if years > 0 and final_equity > 0:
            annualized_return_pct = ((final_equity / initial_balance) ** (1 / years) - 1) * 100

    profit_factor = float(gains / losses) if losses > 0 else (math.inf if gains > 0 else 0.0)

    return {
        "trades": n,
        "wins": wins,
        "losses": n - wins,
        "win_rate_pct": round(wins / n * 100, 2) if n else 0.0,
        "total_return_pct": round(total_return_pct, 2),
        "annualized_return_pct": round(annualized_return_pct, 2),
        "final_equity": round(final_equity, 2),
        "profit_factor": round(profit_factor, 3) if math.isfinite(profit_factor) else profit_factor,
        "max_drawdown_pct": round(max_dd_pct, 2),
        "sharpe_ratio": round(sharpe, 3),
        "sortino_ratio": round(sortino, 3),
        "expectancy_per_trade": round(float(pnls.mean()), 2) if n else 0.0,
        "gross_profit": round(float(gains), 2),
        "gross_loss": round(float(losses), 2),
    }


def validates(metrics: dict, criteria: dict) -> tuple[bool, list[str]]:
    """Vérifie les critères de déploiement (CDC §8.2). Renvoie (ok, raisons)."""
    reasons: list[str] = []
    pf = metrics.get("profit_factor", 0)
    min_pf = float(criteria.get("min_profit_factor", 1.3))
    max_dd = float(criteria.get("max_drawdown_pct", 20.0))
    if not (isinstance(pf, float) and pf == math.inf) and pf < min_pf:
        reasons.append(f"Profit Factor {pf} < {min_pf}")
    if metrics.get("max_drawdown_pct", 100) > max_dd:
        reasons.append(f"Max Drawdown {metrics['max_drawdown_pct']}% > {max_dd}%")
    if metrics.get("trades", 0) < 30:
        reasons.append("Échantillon de trades insuffisant (< 30)")
    return (len(reasons) == 0, reasons)
