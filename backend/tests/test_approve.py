"""POST /api/events/{id}/approve: a person approves the alert; token required; idempotent; no SMS."""

import pytest
from fastapi import HTTPException
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from backend.app import config
from backend.app.models import Event
from backend.app.realtime import hub
from backend.app.routers.events import approve_event

T0 = 1_700_000_000_000  # event times in the past, so approved_ms (now) is later


@pytest.fixture
def session(monkeypatch):
    monkeypatch.setattr(config, "ANALYST_TOKEN", "secret-123")
    monkeypatch.setattr(config, "AT_API_KEY", "")  # these tests never reach Africa's Talking
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        yield s


def add_event(s, alert_status="pending_approval") -> int:
    ev = Event(origin_ms=T0, lat=4.18, lon=9.27, confidence=96, state="confirmed", alert_status=alert_status,
               created_ms=T0, updated_ms=T0, simulated=True)
    s.add(ev)
    s.commit()
    return ev.id


def approve(s, event_id, token="secret-123", analyst="Dr Ndi"):
    return approve_event(event_id=event_id, analyst=analyst, x_analyst_token=token, session=s)


def test_approve_records_analyst_and_time_and_broadcasts(session, monkeypatch):
    sent = []
    monkeypatch.setattr(hub, "publish", lambda type_, data: sent.append((type_, data)))
    out = approve(session, add_event(session))
    assert out["alert_status"] == "approved"
    assert out["approved_by"] == "Dr Ndi" and out["approved_ms"] > T0
    assert sent == [("event_upsert", out)]


def test_wrong_or_missing_token_is_rejected(session):
    ev_id = add_event(session)
    for token in ("wrong", ""):
        with pytest.raises(HTTPException) as e:
            approve(session, ev_id, token=token)
        assert e.value.status_code == 401
    assert session.get(Event, ev_id).alert_status == "pending_approval"


def test_approval_is_switched_off_without_server_token(session, monkeypatch):
    monkeypatch.setattr(config, "ANALYST_TOKEN", "")
    with pytest.raises(HTTPException) as e:
        approve(session, add_event(session), token="")
    assert e.value.status_code == 503


def test_approving_twice_is_safe(session, monkeypatch):
    sent = []
    monkeypatch.setattr(hub, "publish", lambda type_, data: sent.append(type_))
    ev_id = add_event(session)
    first = approve(session, ev_id)
    second = approve(session, ev_id, analyst="Someone else")
    assert second["approved_by"] == "Dr Ndi" and second["approved_ms"] == first["approved_ms"]
    assert sent == ["event_upsert"]  # the second call changes and broadcasts nothing


def test_only_an_alert_waiting_for_approval_can_be_approved(session):
    with pytest.raises(HTTPException) as e:
        approve(session, add_event(session, alert_status="none"))
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:
        approve(session, 999)
    assert e.value.status_code == 404
