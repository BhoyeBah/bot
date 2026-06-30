from goldbot.config import load_config
from goldbot.engine import build_engine


def test_paper_engine_runs_without_error(monkeypatch):
    monkeypatch.setenv("GOLDBOT_MODE", "paper")
    monkeypatch.setenv("GOLDBOT_INITIAL_BALANCE", "10000")
    config = load_config()
    engine = build_engine(config)
    engine.run(max_iterations=400)
    summary = engine.portfolio.summary()
    assert summary["initial_balance"] == 10000
    assert "profit_factor" in summary
    # Le moteur doit avoir traité des barres et exposé un état.
    assert engine.state.iterations > 0
    assert "equity" in engine.state.extra


def test_continuous_feed_runs_beyond_initial_data(monkeypatch):
    """Le moteur paper doit tourner sans s'épuiser (service VPS 24/7)."""
    monkeypatch.setenv("GOLDBOT_MODE", "paper")
    config = load_config()
    engine = build_engine(config)
    # 9000 > 8000 barres initiales : sans le mode continu, le moteur s'arrêterait.
    engine.run(max_iterations=9000)
    assert engine.state.iterations == 9000


def test_kill_switch_flattens(monkeypatch):
    monkeypatch.setenv("GOLDBOT_MODE", "paper")
    config = load_config()
    engine = build_engine(config)
    engine.run(max_iterations=300)
    engine.engage_kill_switch("test arrêt")
    engine.run(max_iterations=50)
    assert engine.kill.engaged
    # Aucune position ne doit rester ouverte après flatten sur kill switch.
    assert len(engine.broker.positions()) == 0
