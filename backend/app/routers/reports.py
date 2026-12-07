"""Citizen reports (web/PWA, SMS, USSD) and phone-sensor triggers. Store only.

Raw phone numbers are hashed with SHA-256 before anything is written.
MMI, location from quarter, status and weight are filled by fusion in M2.
"""

from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..config import TRUST_START
from ..db import get_session
from ..fusion.engine import run_after_input
from ..models import Report, Reporter
from ..util import hash_phone, now_ms

router = APIRouter(prefix="/api", tags=["reports"])


class ReportIn(BaseModel):
    source: Literal["web", "sms", "ussd"] = "web"
    phone: Optional[str] = None  # hashed on arrival, never stored raw
    device_id: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    quarter: Optional[str] = None
    device_ms: Optional[int] = None  # kept for offline-synced reports
    mmi: Optional[int] = Field(default=None, ge=1, le=12)
    answers: Optional[dict] = None
    sounds: bool = False
    visible_signs: list[str] = []
    raw_text: Optional[str] = None
    language: Literal["en", "fr", "pcm"] = "en"
    simulated: bool = False


class SensorTriggerIn(BaseModel):
    device_id: str
    lat: float
    lon: float
    peak_g: float
    ts_ms: int
    simulated: bool = False


def _ensure_reporter(session: Session, phone_hash: Optional[str], simulated: bool) -> None:
    """Create a Reporter row with starting trust the first time we see a phone."""
    if phone_hash and session.get(Reporter, phone_hash) is None:
        session.add(Reporter(phone_hash=phone_hash, trust=TRUST_START, simulated=simulated))


def _public(report: Report) -> dict:
    return report.model_dump()


@router.post("/reports")
def post_report(data: ReportIn, session: Session = Depends(get_session)) -> dict:
    """Store one citizen report."""
    fields = data.model_dump(exclude={"phone"})
    phone_hash = hash_phone(data.phone)
    _ensure_reporter(session, phone_hash, data.simulated)
    row = Report(**fields, phone_hash=phone_hash, received_ms=now_ms())
    session.add(row)
    session.commit()
    run_after_input(session)
    session.refresh(row)
    return _public(row)


@router.post("/sensor/trigger")
def post_sensor_trigger(data: SensorTriggerIn, session: Session = Depends(get_session)) -> dict:
    """Store a phone-as-sensor trigger as a report with source=phone_sensor."""
    row = Report(
        source="phone_sensor",
        device_id=data.device_id,
        lat=data.lat,
        lon=data.lon,
        device_ms=data.ts_ms,
        received_ms=now_ms(),
        answers={"peak_g": data.peak_g},
        simulated=data.simulated,
    )
    session.add(row)
    session.commit()
    run_after_input(session)
    session.refresh(row)
    return _public(row)


@router.get("/reports")
def list_reports(since: int = 0, limit: int = 500, session: Session = Depends(get_session)) -> list[dict]:
    """Reports received after `since` (UTC ms), newest first."""
    rows = session.exec(
        select(Report).where(Report.received_ms > since).order_by(Report.received_ms.desc()).limit(limit)
    ).all()
    return [_public(r) for r in rows]
