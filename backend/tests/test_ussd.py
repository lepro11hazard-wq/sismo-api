"""POST /api/ussd: Africa's Talking menu, saved through the same pipeline as web reports."""

import asyncio

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select
from starlette.requests import Request

from backend.app.models import Report, Reporter
from backend.app.routers import telco
from backend.app.util import hash_phone

PHONE = "+237677000111"


@pytest.fixture
def session():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        yield s


def post(session, text, phone=PHONE, session_id="ATUid_1") -> str:
    """Call the endpoint like Africa's Talking does: a form-encoded body."""
    body = f"sessionId={session_id}&phoneNumber={phone.replace('+', '%2B')}&serviceCode=*384*1%23&text={text}"

    async def receive():
        return {"type": "http.request", "body": body.encode(), "more_body": False}

    req = Request({"type": "http", "method": "POST", "headers": []}, receive)
    return asyncio.run(telco.ussd(req, session=session))


def test_full_menu_path_saves_one_ussd_report(session):
    assert post(session, "").startswith("CON") and "1. Report a tremor" in post(session, "")
    assert "3. Very strong" in post(session, "1")
    reply = post(session, "1*2")
    assert reply.startswith("CON") and "1. Buea Town" in reply and "8. Other" in reply
    assert session.exec(select(Report)).all() == []  # nothing saved before the last answer
    assert post(session, "1*2*3") == "END Thank you. Stay safe."
    [r] = session.exec(select(Report)).all()
    assert (r.source, r.quarter, r.mmi) == ("ussd", "Great Soppo", 5)
    assert (r.lat, r.lon) == (4.162, 9.247)  # filled from the quarter gazetteer, like web/SMS reports


def test_phone_number_is_stored_only_as_sha256(session):
    post(session, "1*1*2")
    r = session.exec(select(Report)).one()
    assert r.phone_hash == hash_phone(PHONE) and PHONE not in str(r.model_dump())
    assert session.get(Reporter, hash_phone(PHONE)) is not None  # trust record, same as web reports


def test_buea_town_and_other(session):
    post(session, "1*3*1", phone="+237600000001")
    post(session, "1*1*8", phone="+237600000002")
    town, other = session.exec(select(Report).order_by(Report.id)).all()
    assert (town.quarter, town.mmi, town.lat) == ("Buea Town", 6, 4.153)
    assert (other.quarter, other.mmi, other.lat) == (None, 3, None)


def test_same_phone_again_is_merged_by_the_shared_pipeline(session):
    post(session, "1*2*2")
    post(session, "1*2*2")
    first, second = session.exec(select(Report).order_by(Report.id)).all()
    assert first.status != "merged" and second.status == "merged"


@pytest.mark.parametrize("text", ["2", "1*4", "1*x", "1*2*9", "1*2*0", "1*2*3*1"])
def test_invalid_choices_end_the_session_and_save_nothing(session, text):
    assert post(session, text).startswith("END Sorry")
    assert session.exec(select(Report)).all() == []
