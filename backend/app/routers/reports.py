"""Citizen reports (web/PWA, SMS, USSD) and phone-sensor triggers.

Raw phone numbers are hashed with SHA-256 before anything is written.
Each input runs fusion and is broadcast live.
"""

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from .. import ingest
from ..db import get_session
from ..models import Report
from ..schemas import ReportIn, SensorTriggerIn
from ..serialize import report_json

router = APIRouter(prefix="/api", tags=["reports"])


@router.post("/reports")
def post_report(data: ReportIn, session: Session = Depends(get_session)) -> dict:
    """Store one citizen report."""
    return report_json(ingest.store_report(session, data))


@router.post("/sensor/trigger")
def post_sensor_trigger(data: SensorTriggerIn, session: Session = Depends(get_session)) -> dict:
    """Store a phone-as-sensor trigger as a report with source=phone_sensor."""
    return report_json(ingest.store_sensor_trigger(session, data))


@router.get("/reports")
def list_reports(since: int = 0, limit: int = 500, session: Session = Depends(get_session)) -> list[dict]:
    """Reports received after `since` (UTC ms), newest first."""
    rows = session.exec(
        select(Report).where(Report.received_ms > since).order_by(Report.received_ms.desc()).limit(limit)
    ).all()
    return [report_json(r) for r in rows]
