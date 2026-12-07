"""Sismo API entry point. Run: uvicorn backend.app.main:app --reload --port 8000

FastAPI does NOT serve the frontend; sismo-web is a separate static site that
calls this API across origins, allowed by CORS via FRONTEND_URL, and listens
to /ws/live for live updates.
"""

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from . import ingest
from .config import FRONTEND_URL
from .db import init_db
from .demo_runner import runner
from .fusion import engine
from .realtime import hub
from .routers import demo, events, reports, seismic, seismoscope, telco

SWEEP_EVERY_S = 15  # station health (120 s rule) and slow rules re-checked even without new input


async def _sweeper() -> None:
    while True:
        await asyncio.sleep(SWEEP_EVERY_S)
        if not engine.GATE.paused:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(ingest.sweep)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO)
    init_db()
    hub.start()
    sweeper = asyncio.create_task(_sweeper())
    yield
    sweeper.cancel()
    await runner.stop()  # stop demo tasks; the data stays
    await hub.stop()


app = FastAPI(title="Sismo API", version="0.3.0-m3", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip().rstrip("/") for o in FRONTEND_URL.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (seismic, seismoscope, reports, events, telco, demo):
    app.include_router(r.router)


@app.get("/")
def health() -> dict:
    return {"name": "sismo-api", "status": "ok", "milestone": "M3", "data": "SIMULATED"}


@app.websocket("/ws/live")
async def ws_live(ws: WebSocket) -> None:
    """Live feed for dashboards. Clients only listen; anything they send is ignored."""
    await hub.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(ws)
