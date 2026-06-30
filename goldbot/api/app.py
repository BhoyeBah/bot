"""Backend API du dashboard de supervision (CDC §5.1 / §9 : API Backend).

Expose en lecture seule l'état du moteur, les positions, les trades et les
performances, et fournit les contrôles d'arrêt d'urgence (kill switch)
protégés par jeton. Le frontend Next.js consomme ces endpoints.

Lancer : `uvicorn goldbot.api.app:app` après avoir initialisé le moteur via
`goldbot serve`, ou utiliser `create_app(engine)` programmatique.
"""
from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from ..engine import TradingEngine, build_engine
from ..config import ROOT, load_config

_STATIC_DIR = ROOT / "dashboard"


def create_app(engine: Optional[TradingEngine] = None, auto_start: bool = False) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Initialisation paresseuse du moteur depuis la config si non fourni.
        if app.state.engine is None:
            app.state.engine = build_engine(load_config())
            if auto_start:
                t = threading.Thread(target=app.state.engine.run, daemon=True)
                t.start()
                app.state.thread = t
        yield

    app = FastAPI(
        title="GoldBot Dashboard API",
        version="1.0.0",
        lifespan=lifespan if engine is None else None,
    )
    app.state.engine = engine
    app.state.thread = None

    def get_engine() -> TradingEngine:
        if app.state.engine is None:
            raise HTTPException(503, "Moteur non initialisé.")
        return app.state.engine

    def require_token(x_api_token: str = Header(default="")) -> None:
        eng = get_engine()
        if x_api_token != eng.config.api_token:
            raise HTTPException(401, "Jeton invalide.")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/status")
    def status(eng: TradingEngine = Depends(get_engine)) -> dict:
        return {
            "mode": eng.config.mode.value,
            "symbol": eng.config.symbol,
            "running": eng.state.running,
            "iterations": eng.state.iterations,
            "errors": eng.state.errors,
            "last_signal": eng.state.last_signal,
            "kill_switch": eng.kill.to_dict(),
            "daily_halt": eng.risk.daily_halt,
            **eng.state.extra,
        }

    @app.get("/positions")
    def positions(eng: TradingEngine = Depends(get_engine)) -> list[dict]:
        return [
            {
                "id": p.id, "side": p.side.value, "volume": p.volume,
                "entry": p.entry_price, "sl": p.stop_loss, "tp": p.take_profit,
                "strategy": p.strategy, "open_time": str(p.open_time),
            }
            for p in eng.broker.positions()
        ]

    @app.get("/performance")
    def performance(eng: TradingEngine = Depends(get_engine)) -> dict:
        return eng.portfolio.summary()

    @app.get("/trades")
    def trades(limit: int = 100, eng: TradingEngine = Depends(get_engine)) -> list[dict]:
        return [
            {
                "strategy": t.strategy, "side": t.side.value, "volume": t.volume,
                "entry": t.entry_price, "exit": t.exit_price, "pnl": t.pnl,
                "reason": t.reason.value, "close_time": str(t.close_time),
            }
            for t in eng.portfolio.trades[-limit:]
        ]

    @app.get("/equity")
    def equity(eng: TradingEngine = Depends(get_engine)) -> list[dict]:
        return [{"time": str(t), "equity": e} for t, e in eng.portfolio.equity_curve[-1000:]]

    # --- Contrôles (protégés) ---
    @app.post("/control/kill", dependencies=[Depends(require_token)])
    def kill(reason: str = "arrêt manuel via dashboard",
             eng: TradingEngine = Depends(get_engine)) -> dict:
        eng.engage_kill_switch(reason)
        return {"kill_switch": eng.kill.to_dict()}

    @app.post("/control/reset-kill", dependencies=[Depends(require_token)])
    def reset_kill(eng: TradingEngine = Depends(get_engine)) -> dict:
        eng.kill.reset()
        return {"kill_switch": eng.kill.to_dict()}

    @app.post("/control/start", dependencies=[Depends(require_token)])
    def start(eng: TradingEngine = Depends(get_engine)) -> dict:
        if app.state.thread and app.state.thread.is_alive():
            return {"running": True, "note": "déjà démarré"}
        t = threading.Thread(target=eng.run, daemon=True, name="goldbot-engine")
        t.start()
        app.state.thread = t
        return {"running": True}

    @app.post("/control/stop", dependencies=[Depends(require_token)])
    def stop(eng: TradingEngine = Depends(get_engine)) -> dict:
        eng.stop()
        return {"running": False}

    # Dashboard statique (lecture seule + contrôles) si présent.
    if _STATIC_DIR.exists():
        @app.get("/", response_class=HTMLResponse)
        def index() -> str:
            return (_STATIC_DIR / "index.html").read_text(encoding="utf-8")

        app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

    return app


# Application ASGI par défaut (uvicorn goldbot.api.app:app).
# GOLDBOT_AUTOSTART=1 démarre le moteur automatiquement au boot (service VPS).
_AUTOSTART = os.getenv("GOLDBOT_AUTOSTART", "").lower() in ("1", "true", "yes", "on")
app = create_app(auto_start=_AUTOSTART)
