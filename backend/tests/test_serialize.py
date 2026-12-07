"""Serializers must return full rows even right after a commit (rows are expired then)."""

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from backend.app.db import seed_stations
from backend.app.models import Report, SeismicPick, SeismoscopeRecord, Station
from backend.app.serialize import pick_json, report_json, scope_json, station_json


@pytest.fixture
def session():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        seed_stations(s)
        yield s


def test_station_json_after_commit(session):
    st = session.get(Station, "EKT")
    st.status = "online"
    session.add(st)
    session.commit()
    out = station_json(st)
    assert out["code"] == "EKT" and out["status"] == "online" and out["label"] == "SIMULATED"


def test_pick_scope_report_json_after_commit(session):
    pick = SeismicPick(station_code="EKT", phase="P", arrival_ms=1, received_ms=2, simulated=True)
    scope = SeismoscopeRecord(scope_id="SC-01", lat=4.17, lon=9.225, peak_displacement_mm=2.0,
                              recorded_ms=1, received_ms=2, simulated=True)
    rep = Report(source="web", quarter="Molyko", received_ms=3, simulated=True)
    session.add_all([pick, scope, rep])
    session.commit()
    assert pick_json(pick)["station_code"] == "EKT"
    assert scope_json(scope)["scope_id"] == "SC-01" and scope_json(scope)["name"] == "Bokwango"
    out = report_json(rep)
    assert out["id"] is not None and out["quarter"] == "Molyko" and out["label"] == "SIMULATED"
