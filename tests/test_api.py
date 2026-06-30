from fastapi.testclient import TestClient

from goldbot.api.app import create_app
from goldbot.config import load_config
from goldbot.engine import build_engine


def _client():
    config = load_config()
    engine = build_engine(config)
    engine.run(max_iterations=300)  # peuple positions/perf
    app = create_app(engine)
    return TestClient(app), engine


def test_health():
    client, _ = _client()
    assert client.get("/health").json() == {"status": "ok"}


def test_status_and_performance():
    client, _ = _client()
    st = client.get("/status").json()
    assert st["symbol"] == "XAUUSD"
    perf = client.get("/performance").json()
    assert "profit_factor" in perf


def test_kill_switch_requires_token():
    client, engine = _client()
    # Sans jeton -> 401.
    assert client.post("/control/kill").status_code == 401
    # Avec jeton -> activé.
    r = client.post("/control/kill", headers={"x-api-token": engine.config.api_token})
    assert r.status_code == 200
    assert r.json()["kill_switch"]["engaged"] is True
