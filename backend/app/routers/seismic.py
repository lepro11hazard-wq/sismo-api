"""Seismic station feed: P/S picks and heartbeats. Each input runs fusion and is broadcast live."""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from .. import ingest
from ..db import get_session
from ..schemas import HeartbeatIn, PickIn

router = APIRouter(prefix="/api/seismic", tags=["seismic"])


@router.post("/picks")
def post_picks(picks: list[PickIn], session: Session = Depends(get_session)) -> dict:
    """Store a batch of picks with the server receive time."""
    try:
        rows = ingest.store_picks(session, picks)
    except ingest.UnknownStation as exc:
        raise HTTPException(404, f"Unknown station {exc}") from exc
    return {"stored": len(rows), "ids": [r.id for r in rows]}


@router.post("/heartbeat")
def post_heartbeat(hb: HeartbeatIn, session: Session = Depends(get_session)) -> dict:
    """Mark a station online and remember when we last heard from it."""
    try:
        station = ingest.store_heartbeat(session, hb)
    except ingest.UnknownStation as exc:
        raise HTTPException(404, f"Unknown station {exc}") from exc
    return {"station_code": station.code, "status": station.status, "simulated": station.simulated}
