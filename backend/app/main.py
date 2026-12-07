"""Sismo API entry point. Run: uvicorn backend.app.main:app --reload --port 8000

FastAPI does NOT serve the frontend; sismo-web is a separate static site that
calls this API across origins, allowed by CORS via FRONTEND_URL.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import FRONTEND_URL
from .db import init_db
from .routers import demo, events, reports, seismic, seismoscope, telco


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Sismo API", version="0.1.0-m1", lifespan=lifespan)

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
    return {"name": "sismo-api", "status": "ok", "milestone": "M1", "data": "SIMULATED"}
