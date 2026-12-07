"""Seismic station feed: P/S picks and heartbeats. Store only (fusion comes in M2)."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session

from ..db import get_session
from ..fusion.engine import run_after_input
from ..models import SeismicPick, Station
from ..util import now_ms

router = APIRouter(prefix="/api/seismic", tags=["seismic"])


class PickIn(BaseModel):
    station_code: str
    phase: str  # P / S
    arrival_ms: int
    amplitude: Optional[float] = None
    frequency_hz: Optional[float] = None
    simulated: bool = False


class HeartbeatIn(BaseModel):
    station_code: str
    ts_ms: int


def _station_or_404(session: Session, code: str) -> Station:
    station = session.get(Station, code)
    if station is None:
        raise HTTPException(404, f"Unknown station {code}")
    return station


@router.post("/picks")
def post_picks(picks: list[PickIn], session: Session = Depends(get_session)) -> dict:
    """Store a batch of picks with the server receive time."""
    received = now_ms()
    for p in picks:
        _station_or_404(session, p.station_code)
        if p.phase not in ("P", "S"):
            raise HTTPException(422, "phase must be P or S")
    rows = [SeismicPick(**p.model_dump(), received_ms=received) for p in picks]
    session.add_all(rows)
    session.commit()
    run_after_input(session)
    return {"stored": len(rows), "ids": [r.id for r in rows]}


@router.post("/heartbeat")
def post_heartbeat(hb: HeartbeatIn, session: Session = Depends(get_session)) -> dict:
    """Mark a station online and remember when we last heard from it."""
    station = _station_or_404(session, hb.station_code)
    station.last_heartbeat_ms = hb.ts_ms
    station.status = "online"
    session.add(station)
    session.commit()
    run_after_input(session)
    return {"station_code": station.code, "status": station.status, "simulated": station.simulated}
