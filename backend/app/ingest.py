"""Store one input, broadcast it, run fusion, broadcast what fusion changed.

Used by the HTTP routers and by the in-process demo/Story runner, so both
behave the same way.
"""

from sqlmodel import Session

from . import schemas
from .config import TRUST_START
from .db import engine as db_engine
from .fusion import engine
from .models import Event, Report, Reporter, SeismicPick, SeismoscopeRecord, Station
from .realtime import hub
from .serialize import event_json, pick_json, report_json, scope_json, station_json
from .util import hash_phone, now_ms


class UnknownStation(ValueError):
    pass


# --- broadcasting fusion results ---------------------------------------------------------

def publish_changes(session: Session, result: dict | None) -> None:
    """Send every station, report and event the engine changed, then its notifications."""
    if not result:
        return
    for code in result["stations_changed"]:
        hub.publish("station_status", station_json(session.get(Station, code)))
    for rid in result["reports_changed"]:
        hub.publish("report", report_json(session.get(Report, rid)))
    for eid in result["events_changed"]:
        hub.publish("event_upsert", event_json(session.get(Event, eid)))
    if not engine.GATE.hold_notifications:
        for n in result["notifications"]:
            hub.publish("analyst_notification", n)


def fuse(session: Session) -> None:
    publish_changes(session, engine.run_after_input(session))


# --- stores ------------------------------------------------------------------------------

def store_picks(session: Session, picks: list[schemas.PickIn]) -> list[SeismicPick]:
    for p in picks:
        if session.get(Station, p.station_code) is None:
            raise UnknownStation(p.station_code)
    received = now_ms()
    rows = [SeismicPick(**p.model_dump(), received_ms=received) for p in picks]
    session.add_all(rows)
    session.commit()
    for r in rows:
        hub.publish("pick", pick_json(r))
    fuse(session)
    return rows


def store_heartbeat(session: Session, hb: schemas.HeartbeatIn) -> Station:
    station = session.get(Station, hb.station_code)
    if station is None:
        raise UnknownStation(hb.station_code)
    came_back = station.status != "online"
    station.last_heartbeat_ms, station.status = hb.ts_ms, "online"
    session.add(station)
    session.commit()
    if came_back:
        hub.publish("station_status", station_json(station))
    fuse(session)
    return station


def store_scopes(session: Session, records: list[dict]) -> list[SeismoscopeRecord]:
    received = now_ms()
    rows = [SeismoscopeRecord(**r, received_ms=received) for r in records]
    session.add_all(rows)
    session.commit()
    for r in rows:
        hub.publish("scope", scope_json(r))
    fuse(session)
    return rows


def _add_report(session: Session, row: Report) -> Report:
    if row.phone_hash and session.get(Reporter, row.phone_hash) is None:
        session.add(Reporter(phone_hash=row.phone_hash, trust=TRUST_START, simulated=row.simulated))
    session.add(row)
    session.commit()
    hub.publish("report", report_json(row))
    fuse(session)
    session.refresh(row)
    return row


def store_report(session: Session, data: schemas.ReportIn) -> Report:
    fields = data.model_dump(exclude={"phone"})
    return _add_report(session, Report(**fields, phone_hash=hash_phone(data.phone), received_ms=now_ms()))


def store_sensor_trigger(session: Session, data: schemas.SensorTriggerIn) -> Report:
    row = Report(source="phone_sensor", device_id=data.device_id, lat=data.lat, lon=data.lon,
                 device_ms=data.ts_ms, received_ms=now_ms(), answers={"peak_g": data.peak_g},
                 simulated=data.simulated)
    return _add_report(session, row)


# --- simulator actions in-process ----------------------------------------------------------

def dispatch(path: str, payload) -> None:
    """Apply one simulator action (path + JSON payload) without HTTP, in its own session."""
    with Session(db_engine) as session:
        if path == "/api/seismic/picks":
            store_picks(session, [schemas.PickIn(**p) for p in payload])
        elif path == "/api/seismic/heartbeat":
            store_heartbeat(session, schemas.HeartbeatIn(**payload))
        elif path == "/api/seismoscope":
            store_scopes(session, [schemas.ScopeIn(**payload).model_dump()])
        elif path == "/api/reports":
            store_report(session, schemas.ReportIn(**payload))
        elif path == "/api/sensor/trigger":
            store_sensor_trigger(session, schemas.SensorTriggerIn(**payload))
        else:
            raise ValueError(f"unknown simulator path {path}")


def run_engine(sources: tuple[str, ...] = engine.ALL_SOURCES) -> None:
    """Run fusion now on the chosen sources (Story mode) and broadcast the changes."""
    with Session(db_engine) as session:
        publish_changes(session, engine.run_safely(session, sources))


def sweep() -> None:
    """Periodic check (station health, silent quarters) when nothing new arrives."""
    with Session(db_engine) as session:
        fuse(session)
