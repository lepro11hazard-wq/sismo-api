"""Read endpoints: events, stations and the quarters gazetteer.

Events stay empty until the fusion engine exists (M2). /api/events/{id}/approve
and the /lowband feed arrive in M4/M5.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from ..db import get_session
from ..models import Event, Station
from ..util import load_data

router = APIRouter(prefix="/api", tags=["events"])


@router.get("/events")
def list_events(session: Session = Depends(get_session)) -> list[dict]:
    rows = session.exec(select(Event).order_by(Event.updated_ms.desc())).all()
    return [r.model_dump() for r in rows]


@router.get("/events/{event_id}")
def get_event(event_id: int, session: Session = Depends(get_session)) -> dict:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(404, "Event not found")
    return event.model_dump()


@router.get("/stations")
def list_stations(session: Session = Depends(get_session)) -> list[dict]:
    """Stations with health. Every station is SIMULATED in this prototype."""
    rows = session.exec(select(Station).order_by(Station.code)).all()
    return [{**r.model_dump(), "label": "SIMULATED" if r.simulated else None} for r in rows]


@router.get("/quarters")
def list_quarters() -> dict:
    return load_data("quarters.json")


@router.get("/seismoscopes")
def list_seismoscopes() -> dict:
    """Seismoscope sites (SIMULATED placeholders)."""
    return load_data("seismoscopes.json")
