"""Read endpoints: events (with linked inputs and explanation), stations, quarters, seismoscopes.

GET /api/seismoscopes/records?event_id= restores the map after a reload.
POST /api/events/{id}/approve records a human approval, then sends the alert via the Africa's Talking
SANDBOX to the test numbers (sms_gateway). The /lowband feed arrives in M4.
"""

import hmac

from fastapi import APIRouter, Body, Depends, Header, HTTPException
from sqlmodel import Session, select

from .. import config, sms_gateway
from ..db import get_session
from ..models import Event, Report, SeismoscopeRecord, Station
from ..realtime import hub
from ..serialize import event_json, scope_json, station_json
from ..util import load_data, now_ms

router = APIRouter(prefix="/api", tags=["events"])

REPORT_FIELDS = ("id", "source", "quarter", "lat", "lon", "mmi", "status", "reason", "weight",
                 "device_ms", "received_ms", "simulated")


def _event_or_404(session: Session, event_id: int) -> Event:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(404, "Event not found")
    return event


@router.get("/events")
def list_events(session: Session = Depends(get_session)) -> list[dict]:
    rows = session.exec(select(Event).order_by(Event.updated_ms.desc())).all()
    return [event_json(r) for r in rows]


@router.get("/events/{event_id}")
def get_event(event_id: int, session: Session = Depends(get_session)) -> dict:
    """The event with its linked inputs: reports, seismoscope records and stations used."""
    event = _event_or_404(session, event_id)
    reports = session.exec(select(Report).where(Report.event_id == event_id).order_by(Report.id)).all()
    details = (event.breakdown or {}).get("details") or {}
    return {
        **event_json(event),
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


@router.post("/events/{event_id}/approve")
def approve_event(event_id: int, analyst: str = Body("analyst", embed=True),
                  x_analyst_token: str = Header(""), session: Session = Depends(get_session)) -> dict:
    """A person approves the public alert for an event that is waiting for approval.

    Needs the X-Analyst-Token header to match the ANALYST_TOKEN env var (PRD section 7); if the
    variable is not set, approval is switched off. Records who approved and when, then tells every
    dashboard over /ws/live. Only then is the alert SMS sent, through the Africa's Talking SANDBOX
    to the AT_TEST_NUMBERS (skipped and logged if not configured). Approving twice changes nothing
    and sends nothing again.
    """
    if not config.ANALYST_TOKEN:
        raise HTTPException(503, "Approval is switched off: set ANALYST_TOKEN on the server")
    if not hmac.compare_digest(x_analyst_token.encode(), config.ANALYST_TOKEN.encode()):
        raise HTTPException(401, "Wrong analyst token")
    event = _event_or_404(session, event_id)
    if event.alert_status == "approved":
        return event_json(event)
    if event.alert_status != "pending_approval":
        raise HTTPException(409, "This event has no alert waiting for approval")
    event.alert_status = "approved"
    event.approved_by = (analyst or "analyst").strip()[:60] or "analyst"
    event.approved_ms = event.updated_ms = now_ms()
    session.add(event)
    session.commit()  # the approval is saved before anything is sent
    event.alert_sms = sms_gateway.send_alert(event)
    session.add(event)
    session.commit()
    out = event_json(event)
    hub.publish("event_upsert", out)
    return out


@router.get("/stations")
def list_stations(session: Session = Depends(get_session)) -> list[dict]:
    """Stations with health. Every station is SIMULATED in this prototype."""
    rows = session.exec(select(Station).order_by(Station.code)).all()
    return [station_json(r) for r in rows]


@router.get("/quarters")
def list_quarters() -> dict:
    return load_data("quarters.json")


@router.get("/seismoscopes/records")
def list_scope_records(event_id: int | None = None, limit: int = 200,
                       session: Session = Depends(get_session)) -> list[dict]:
    """Seismoscope records, newest first. With event_id: only the records fusion attached to that
    event, each with its intensity check (mmi, predicted_mmi, label). All SIMULATED in the demo."""
    if event_id is None:
        rows = session.exec(select(SeismoscopeRecord).order_by(SeismoscopeRecord.recorded_ms.desc()).limit(limit)).all()
        return [scope_json(r) for r in rows]
    event = _event_or_404(session, event_id)
    checks = {c["id"]: c for c in ((event.breakdown or {}).get("details") or {}).get("scopes", [])}
    if not checks:
        return []
    rows = session.exec(select(SeismoscopeRecord).where(SeismoscopeRecord.id.in_(list(checks)))).all()
    keep = ("mmi", "predicted_mmi", "residual", "label", "distance_km")
    return [{**scope_json(r), "check": {k: checks[r.id].get(k) for k in keep}}
            for r in sorted(rows, key=lambda r: r.recorded_ms)]


@router.get("/seismoscopes")
def list_seismoscopes() -> dict:
    """Seismoscope sites (SIMULATED placeholders)."""
    return load_data("seismoscopes.json")
