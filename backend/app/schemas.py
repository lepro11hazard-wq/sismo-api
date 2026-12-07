"""Request bodies for the ingest endpoints (shared by HTTP routes and the in-process demo runner)."""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class PickIn(BaseModel):
    station_code: str
    phase: Literal["P", "S"]
    arrival_ms: int
    amplitude: Optional[float] = None
    frequency_hz: Optional[float] = None
    simulated: bool = False


class HeartbeatIn(BaseModel):
    station_code: str
    ts_ms: int


class ScopeIn(BaseModel):
    scope_id: str
    lat: float
    lon: float
    peak_displacement_mm: float
    direction_deg: Optional[float] = None
    recorded_ms: int
    simulated: bool = False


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
