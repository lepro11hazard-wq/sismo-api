"""Approved alert -> Africa's Talking SANDBOX SMS to test numbers; never without approval."""

import json
import urllib.parse

import pytest
from fastapi import HTTPException
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from backend.app import config, sms_gateway
from backend.app.models import Event
from backend.app.routers.events import approve_event

T0 = 1_700_000_000_000
NUMBERS = ["+254711000001", "+254711000002"]


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def read(self):
        return json.dumps(self.data).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def calls(monkeypatch):
    """Ready sandbox config; every HTTP request is captured instead of sent."""
    monkeypatch.setattr(config, "ANALYST_TOKEN", "secret-123")
    monkeypatch.setattr(config, "AT_USERNAME", "sandbox")
    monkeypatch.setattr(config, "AT_API_KEY", "test-key")
    monkeypatch.setattr(config, "AT_TEST_NUMBERS", list(NUMBERS))
    sent = []

    def fake_urlopen(req, timeout):
        sent.append(req)
        return FakeResponse({"SMSMessageData": {"Recipients": [{"status": "Success"} for _ in NUMBERS]}})

    monkeypatch.setattr(sms_gateway.urllib.request, "urlopen", fake_urlopen)
    return sent


@pytest.fixture
def session():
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


def approve(s, event_id, token="secret-123"):
    return approve_event(event_id=event_id, analyst="Dr Ndi", x_analyst_token=token, session=s)


def test_approval_sends_one_sandbox_sms_to_the_test_numbers(session, calls):
    out = approve(session, add_event(session))
    [req] = calls
    assert req.full_url == sms_gateway.SANDBOX_URL and "sandbox" in req.full_url
    assert req.get_header("Apikey") == "test-key"
    form = urllib.parse.parse_qs(req.data.decode())
    assert form["username"] == ["sandbox"] and form["to"] == [",".join(NUMBERS)]
    assert "SIMULATED TEST ALERT (sandbox)" in form["message"][0]
    assert out["alert_sms"] == "SANDBOX · sent to 2 of 2 test numbers"
    assert "+2547" not in json.dumps(out)  # numbers are not stored or returned


def test_nothing_is_sent_without_approval(session, calls):
    ev_id = add_event(session)
    with pytest.raises(HTTPException):
        approve(session, ev_id, token="wrong")
    with pytest.raises(HTTPException):
        approve(session, add_event(session, alert_status="none"))
    assert calls == []


def test_approving_twice_sends_once(session, calls):
    ev_id = add_event(session)
    approve(session, ev_id)
    approve(session, ev_id)
    assert len(calls) == 1


@pytest.mark.parametrize("name, value, reason", [
    ("AT_API_KEY", "", "AT_API_KEY not set"),
    ("AT_TEST_NUMBERS", [], "AT_TEST_NUMBERS not set"),
    ("AT_USERNAME", "my-live-app", "only the sandbox is allowed"),
])
def test_missing_settings_skip_sending_and_say_why(session, calls, monkeypatch, name, value, reason):
    monkeypatch.setattr(config, name, value)
    out = approve(session, add_event(session))
    assert calls == []
    assert out["alert_status"] == "approved" and out["alert_sms"].startswith("SANDBOX · not sent")
    assert reason in out["alert_sms"]


def test_network_failure_keeps_the_approval(session, calls, monkeypatch):
    def boom(req, timeout):
        raise sms_gateway.urllib.error.URLError("no route")
    monkeypatch.setattr(sms_gateway.urllib.request, "urlopen", boom)
    out = approve(session, add_event(session))
    assert out["alert_status"] == "approved" and out["alert_sms"].startswith("SANDBOX · sending failed")
