"""Module de backtesting (CDC §8)."""
from .engine import BacktestEngine, BacktestResult
from .metrics import compute_metrics

__all__ = ["BacktestEngine", "BacktestResult", "compute_metrics"]
