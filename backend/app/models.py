"""SQLModel tables (PRD section 6).

All timestamps are UTC milliseconds. All coordinates are WGS84 decimal degrees.
`simulated` marks every row produced by the simulator so the API and UI can label it.
"""

from typing import Optional

from sqlalchemy import JSON, BigInteger, Column
from sqlmodel import Field, SQLModel


def _ms_field(nullable: bool = True, **kw):
    """A UTC-milliseconds column (BIGINT so it never overflows)."""
    return Field(default=None, sa_column=Column(BigInteger, nullable=nullable), **kw)


class Station(SQLModel, table=True):
    code: str = Field(primary_key=True)
    name: str
    lat: float
    lon: float
    elevation_m: float = 0
    kind: str = "digital"
    status: str = "offline"  # online / offline
    last_heartbeat_ms: Optional[int] = _ms_field()
    simulated: bool = True


class SeismicPick(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    station_code: str = Field(foreign_key="station.code", index=True)
    phase: str  # P / S
    arrival_ms: int = _ms_field(nullable=False)
    amplitude: Optional[float] = None
    frequency_hz: Optional[float] = None
    received_ms: int = _ms_field(nullable=False)
    simulated: bool = False


class SeismoscopeRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    scope_id: str = Field(index=True)
    lat: float
    lon: float
    peak_displacement_mm: float
    direction_deg: Optional[float] = None
    recorded_ms: int = _ms_field(nullable=False)
    received_ms: int = _ms_field(nullable=False)
    simulated: bool = False


class Report(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    source: str  # web / sms / ussd / phone_sensor
    phone_hash: Optional[str] = Field(default=None, index=True)
    device_id: Optional[str] = Field(default=None, index=True)
    lat: Optional[float] = None
    lon: Optional[float] = None
    quarter: Optional[str] = None
    device_ms: Optional[int] = _ms_field()
    received_ms: int = _ms_field(nullable=False)
    mmi: Optional[int] = None  # 1-12, filled by fusion (M2) when not given
    answers: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    sounds: bool = False
    visible_signs: list = Field(default_factory=list, sa_column=Column(JSON))
    raw_text: Optional[str] = None
    language: str = "en"
    status: str = "pending"  # pending / accepted / flagged / rejected / merged
    reason: Optional[str] = None
    weight: Optional[float] = None  # 0-1
    event_id: Optional[int] = Field(default=None, foreign_key="event.id")
    simulated: bool = False


class Reporter(SQLModel, table=True):
    phone_hash: str = Field(primary_key=True)
    trust: float = 0.5
    n_confirmed: int = 0
    n_rejected: int = 0
    simulated: bool = False


class Event(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    origin_ms: int = _ms_field(nullable=False)
    lat: float
    lon: float
    depth_km: Optional[float] = None
    magnitude_est: Optional[float] = None
    uncertainty_km: Optional[float] = None
    zone_geojson: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    confidence: int = 0
    breakdown: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    # [{ms, score, delta, component, reason}] - why the score moved (PRD 8.8)
    score_history: list = Field(default_factory=list, sa_column=Column(JSON))
    # [{kind, severity, text, refs}] - missing or conflicting evidence (PRD 8.8)
    evidence_issues: list = Field(default_factory=list, sa_column=Column(JSON))
    state: str = "candidate"
    n_stations: int = 0
    n_scopes: int = 0
    n_reports: int = 0
    alert_status: str = "none"  # none / pending_approval / approved
    approved_by: Optional[str] = None  # analyst name given at POST /api/events/{id}/approve
    approved_ms: Optional[int] = _ms_field()
    alert_sms: Optional[str] = None  # sandbox SMS result after approval, e.g. "SANDBOX · sent to 2 of 2 test numbers"
    created_ms: int = _ms_field(nullable=False)
    updated_ms: int = _ms_field(nullable=False)
    simulated: bool = False
