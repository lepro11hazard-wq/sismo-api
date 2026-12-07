"""Read endpoints: events (with linked inputs and explanation), stations, quarters, seismoscopes.

/api/events/{id}/approve and the /lowband feed arrive in M4/M5.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from ..db import get_session
from ..models import Event, Report, Station
from ..util import load_data

router = APIRouter(prefix="/api", tags=["events"])

REPORT_FIELDS = ("id", "source", "quarter", "lat", "lon", "mmi", "status", "reason", "weight",
                 "device_ms", "received_ms", "simulated")


def _event_or_404(session: Session, event_id: int) -> Event:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(404, "Event not found")
    return event


def _event_json(e: Event) -> dict:
    out = e.model_dump()
    out["label"] = "SIMULATED" if e.simulated else None
    out["magnitude_label"] = "approximate"
    return out


@router.get("/events")
def list_events(session: Session = Depends(get_session)) -> list[dict]:
    rows = session.exec(select(Event).order_by(Event.updated_ms.desc())).all()
    return [_event_json(r) for r in rows]


@router.get("/events/{event_id}")
def get_event(event_id: int, session: Session = Depends(get_session)) -> dict:
    """The event with its linked inputs: reports, seismoscope records and stations used."""
    event = _event_or_404(session, event_id)
    reports = session.exec(select(Report).where(Report.event_id == event_id).order_by(Report.id)).all()
    details = (event.breakdown or {}).get("details") or {}
    return {
        **_event_json(event),
        "linked": {
            "stations": details.get("stations", []),
            "seismoscopes": details.get("scopes", []),
            "reports": [{k: getattr(r, k) for k in REPORT_FIELDS} for r in reports],
        },
    }


@router.get("/events/{event_id}/explain")
def explain_event(event_id: int, session: Session = Depends(get_session)) -> dict:
    """Why this score: score, breakdown, score history and evidence gaps/conflicts (PRD 8.8)."""
    e = _event_or_404(session, event_id)
    breakdown = {k: v for k, v in (e.breakdown or {}).items() if k != "details"}
    return {
        "id": e.id,
        "state": e.state,
        "confidence": e.confidence,
        "breakdown": breakdown,
        "score_history": e.score_history,
        "evidence_issues": e.evidence_issues,
        "alert_status": e.alert_status,
        "simulated": e.simulated,
    }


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
