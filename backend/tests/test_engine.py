"""End-to-end tests of the fusion engine on an in-memory database."""

import math

import numpy as np
import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from backend.app import config
from backend.app.db import seed_stations
from backend.app.fusion import engine
from backend.app.fusion.intensity import hypocentral_km, predicted_mmi
from backend.app.fusion.locate import distance_km
from backend.app.models import Event, Report, Reporter, SeismicPick, SeismoscopeRecord, Station
from backend.app.util import hash_phone, load_data

T0 = 1_800_000_000_000  # origin time
EV = {"lat": 4.18, "lon": 9.27, "depth_km": 8.0}
MAG = 3.4


@pytest.fixture
def session():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        seed_stations(s)
        yield s


def heartbeat_all(s, ts, skip=()):
    for st in s.exec(select(Station)).all():
        if st.code not in skip:
            st.last_heartbeat_ms, st.status = ts, "online"
    s.commit()


def add_picks(s, codes=None, seed=0):
    rng = np.random.default_rng(seed)
    for st in load_data("stations.json")["stations"]:
        if codes and st["code"] not in codes:
            continue
        r = hypocentral_km(st["lat"], st["lon"], EV)
        travel = r / config.P_VELOCITY_KMS + rng.uniform(-0.1, 0.1)
        amp = 10 ** (MAG - config.MAG_LOG_DIST * math.log10(r) - config.MAG_LIN_DIST * r - config.MAG_CONST)
        s.add(SeismicPick(station_code=st["code"], phase="P", arrival_ms=T0 + int(travel * 1000),
                          amplitude=amp, received_ms=T0 + 10_000))
    s.commit()


def add_report(s, quarter, mmi, phone, t_offset_s=30, source="sms", lat=None, lon=None, signs=()):
    q = next(x for x in load_data("quarters.json")["quarters"] if x["name"] == quarter)
    r = Report(source=source, phone_hash=hash_phone(phone), quarter=quarter, mmi=mmi,
               lat=lat if lat is not None else q["lat"], lon=lon if lon is not None else q["lon"],
               device_ms=T0 + t_offset_s * 1000, received_ms=T0 + t_offset_s * 1000, visible_signs=list(signs))
    s.add(r)
    if r.phone_hash and s.get(Reporter, r.phone_hash) is None:
        s.add(Reporter(phone_hash=r.phone_hash))
    s.commit()
    return r


def consistent_mmi(quarter):
    q = next(x for x in load_data("quarters.json")["quarters"] if x["name"] == quarter)
    return int(round(predicted_mmi(hypocentral_km(q["lat"], q["lon"], EV), MAG)))


def add_scopes(s, ids=("SC-01", "SC-02", "SC-05")):
    from backend.app.fusion.normalize import displacement_to_mmi  # noqa: F401
    table = dict((m, d) for d, m in config.SCOPE_DISPLACEMENT_TO_MMI)
    for sc in load_data("seismoscopes.json")["seismoscopes"]:
        if sc["scope_id"] in ids:
            mmi = int(round(predicted_mmi(hypocentral_km(sc["lat"], sc["lon"], EV), MAG)))
            s.add(SeismoscopeRecord(scope_id=sc["scope_id"], lat=sc["lat"], lon=sc["lon"],
                                    peak_displacement_mm=table[mmi] * 1.2, recorded_ms=T0 + 3000, received_ms=T0 + 5000))
    s.commit()


BUEA = ["Molyko", "Bokwango", "Great Soppo", "Bonduma", "Mile 16", "Muea"]


def full_tremor(s):
    heartbeat_all(s, T0)
    add_picks(s)
    add_scopes(s)
    for i in range(30):
        q = BUEA[i % len(BUEA)]
        add_report(s, q, consistent_mmi(q), f"+2376{i:08d}", t_offset_s=20 + i)


def only_event(s):
    events = s.exec(select(Event)).all()
    assert len(events) == 1
    return events[0]


def test_picks_only_open_candidate_near_epicenter(session):
    heartbeat_all(session, T0)
    add_picks(session)
    engine.run(session, now_ms=T0 + 15_000)
    ev = only_event(session)
    assert distance_km(ev.lat, ev.lon, 4.18, 9.27) < 3
    assert ev.state == "candidate"
    assert ev.breakdown["instruments"] == 39
    assert ev.n_stations == 6
    assert ev.magnitude_est == pytest.approx(MAG, abs=0.2)
    assert ev.score_history[0]["component"] == "instruments"
    assert "6 stations agree" in ev.score_history[0]["reason"]


def test_full_tremor_is_confirmed_with_breakdown_and_pending_alert(session):
    full_tremor(session)
    engine.run(session, now_ms=T0 + 60_000)
    ev = only_event(session)
    assert ev.state == "confirmed", ev.breakdown
    assert ev.confidence >= 80
    assert set(ev.breakdown) >= {"instruments", "seismoscopes", "citizens", "coherence"}
    assert ev.breakdown["seismoscopes"] == 20
    assert ev.alert_status == "pending_approval"
    assert ev.n_reports == 30
    statuses = {r.status for r in session.exec(select(Report)).all()}
    assert statuses == {"accepted"}


def test_limbe_prank_rejected_with_reason_and_trust_drops(session):
    full_tremor(session)
    prank = add_report(session, "Limbe", 6, "+237699999999", t_offset_s=40)
    engine.run(session, now_ms=T0 + 60_000)
    session.refresh(prank)
    assert prank.status == "rejected"
    assert "Limbe" in prank.reason and "above the predicted" in prank.reason
    assert session.get(Reporter, prank.phone_hash).trust == pytest.approx(0.35)
    ev = only_event(session)
    assert any("rejected" in h["reason"] for h in ev.score_history)


def test_duplicates_are_merged_into_first(session):
    full_tremor(session)
    dup = add_report(session, "Molyko", consistent_mmi("Molyko"), "+237600000000", t_offset_s=55)
    engine.run(session, now_ms=T0 + 60_000)
    session.refresh(dup)
    assert dup.status == "merged"
    assert "Duplicate" in dup.reason
    assert dup.event_id == only_event(session).id


def test_confirmed_reporters_gain_trust(session):
    full_tremor(session)
    engine.run(session, now_ms=T0 + 60_000)
    engine.run(session, now_ms=T0 + 61_000)
    assert session.get(Reporter, hash_phone("+237600000001")).trust == pytest.approx(0.55)


def test_station_offline_widens_zone_drops_score_and_adds_missing_issue(session):
    full_tremor(session)
    engine.run(session, now_ms=T0 + 60_000)
    engine.run(session, now_ms=T0 + 60_000)  # let reporter trust settle
    before = only_event(session)
    u0, c0 = before.uncertainty_km, before.confidence
    heartbeat_all(session, T0 + 100_000, skip=("BAK",))
    engine.run(session, now_ms=T0 + 200_000)  # BAK's last heartbeat is 200 s old
    ev = only_event(session)
    assert session.get(Station, "BAK").status == "offline"
    assert ev.uncertainty_km > u0
    assert 0 < c0 - ev.confidence <= 10
    assert any(i["kind"] == "missing" and "BAK offline" in i["text"] for i in ev.evidence_issues)
    assert any("BAK went offline" in h["reason"] for h in ev.score_history)


def test_crowd_only_reports_make_unverified_crowd_without_alert(session):
    heartbeat_all(session, T0)
    for i in range(10):
        add_report(session, "Molyko", 5, f"+2376700{i:05d}", t_offset_s=i * 10, signs=["ash"] if i < 3 else [])
    out = engine.run(session, now_ms=T0 + 200_000)
    ev = only_event(session)
    assert ev.state == "unverified_crowd"
    assert ev.alert_status == "none"
    assert ev.breakdown["instruments"] == 0
    assert any(i["kind"] == "conflict" and "report ash" in i["text"] for i in ev.evidence_issues)
    assert any(n["type"] == "analyst_notification" for n in out["notifications"])


def test_single_station_trigger_is_noise_and_makes_no_event(session):
    heartbeat_all(session, T0)
    add_picks(session, codes={"MAL"})
    out = engine.run(session, now_ms=T0 + 30_000)
    assert session.exec(select(Event)).all() == []
    assert len(out["noise_pick_ids"]) == 1


def test_report_before_origin_is_flagged(session):
    full_tremor(session)
    early = add_report(session, "Molyko", 4, "+237655555555", t_offset_s=-120)
    early.received_ms = T0 + 30_000  # arrived during the event, but claims it was felt 2 min before
    session.commit()
    engine.run(session, now_ms=T0 + 60_000)
    session.refresh(early)
    assert early.status == "flagged"
    ev = only_event(session)
    assert any(i["text"] == "1 reports timed before the event started" for i in ev.evidence_issues)


def test_silent_seismoscope_within_25km_is_a_missing_issue(session):
    full_tremor(session)  # SC-01, SC-02, SC-05 record; SC-03 Limbe stays silent
    engine.run(session, now_ms=T0 + 60_000)
    texts = [i["text"] for i in only_event(session).evidence_issues]
    assert "SC-03 Limbe did not trigger (expected MMI III)" in texts


def test_sources_limit_what_the_engine_fuses(session):
    full_tremor(session)
    engine.run(session, now_ms=T0 + 60_000, sources=("picks",))
    ev = only_event(session)
    assert ev.breakdown["seismoscopes"] == 0 and ev.breakdown["citizens"] == 0
    assert {r.status for r in session.exec(select(Report)).all()} == {"pending"}
    engine.run(session, now_ms=T0 + 60_000, sources=("picks", "scopes"))
    assert only_event(session).breakdown["seismoscopes"] == 20
    engine.run(session, now_ms=T0 + 60_000)
    assert only_event(session).state == "confirmed"


def test_run_reports_what_changed(session):
    full_tremor(session)
    out = engine.run(session, now_ms=T0 + 60_000)
    assert out["events_changed"] == [1]
    assert len(out["reports_changed"]) == 30
    out = engine.run(session, now_ms=T0 + 60_000)  # trust settles: weights change, statuses do not
    out = engine.run(session, now_ms=T0 + 60_000)
    assert out["events_changed"] == [] and out["reports_changed"] == []


def test_paused_gate_skips_fusion(session):
    full_tremor(session)
    engine.GATE.paused = True
    try:
        assert engine.run_after_input(session) is None
        assert session.exec(select(Event)).all() == []
    finally:
        engine.GATE.paused = False


def test_engine_is_idempotent_once_trust_has_settled(session):
    full_tremor(session)
    engine.run(session, now_ms=T0 + 60_000)  # first run raises trust of confirmed reporters
    engine.run(session, now_ms=T0 + 60_000)  # second run re-weights with the new trust
    ev = only_event(session)
    snapshot = (ev.confidence, ev.state, len(ev.score_history))
    engine.run(session, now_ms=T0 + 60_000)
    ev = only_event(session)
    assert (ev.confidence, ev.state, len(ev.score_history)) == snapshot
