import pytest

from goldbot.config import load_config
from goldbot.data.simulated_feed import generate_ohlc
from goldbot.models import SymbolSpec


@pytest.fixture
def spec() -> SymbolSpec:
    return SymbolSpec(
        symbol="XAUUSD",
        contract_size=100.0,
        point=0.01,
        digits=2,
        volume_min=0.01,
        volume_max=50.0,
        volume_step=0.01,
        point_value_per_lot=1.0,
    )


@pytest.fixture
def config():
    return load_config()


@pytest.fixture
def ohlc():
    return generate_ohlc(2000, timeframe="M15", seed=7)
