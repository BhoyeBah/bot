"""Moteur de stratégies (CDC §5.2.2 / §6)."""
from .base import Strategy
from .breakout import Breakout
from .mean_reversion import MeanReversion
from .registry import REGISTRY, build_strategies
from .trend_following import TrendFollowing

__all__ = [
    "Strategy",
    "TrendFollowing",
    "MeanReversion",
    "Breakout",
    "REGISTRY",
    "build_strategies",
]
