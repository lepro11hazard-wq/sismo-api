import pytest

from backend.app.fusion import confidence as c


@pytest.mark.parametrize("n, rms, expected", [
    (2, 0.1, 0),     # fewer than 3 stations
    (3, 0.25, 25),   # base
    (3, 0.1, 30),    # +5 good RMS
    (6, 0.1, 39),    # 25 + 9, +5
    (9, 0.1, 40),    # capped at 35 + 5
    (4, 0.5, 18),    # 28 - (0.2 s * 50)
    (3, 2.0, 0),     # never below 0
])
def test_instrument_score(n, rms, expected):
    assert c.instrument_score(n, rms) == expected


def test_scope_score_is_share_of_nearby_triggered_scopes_that_agree():
    assert c.scope_score(0, 0) == 0
    assert c.scope_score(3, 3) == 20
    assert c.scope_score(2, 4) == 10
    assert c.scope_score(5, 3) == 20


def test_citizen_score():
    assert c.citizen_score([], 0, 0) == 0
    assert c.citizen_score([0.5] * 40, 40, 40) == 30
    assert c.citizen_score([0.5] * 20, 20, 20) == 15       # sum 10 / 20 -> half
    assert c.citizen_score([0.5] * 40, 36, 40) == 27       # 90 % consistent


def test_coherence_score():
    assert c.coherence_score([]) == 0
    assert c.coherence_score([0, 0]) == 10
    assert c.coherence_score([1.25, -1.25]) == 5
    assert c.coherence_score([3, 4]) == 0


def test_breakdown_total():
    b = {"instruments": 39, "seismoscopes": 20, "citizens": 28, "coherence": 8}
    assert c.total(b) == 95


@pytest.mark.parametrize("kw, expected", [
    ({"score": 95, "instruments": 39}, "confirmed"),
    ({"score": 85, "instruments": 15}, "probable"),          # confirmed needs instruments >= 20
    ({"score": 60, "instruments": 39}, "probable"),
    ({"score": 39, "instruments": 39}, "candidate"),
    ({"score": 95, "instruments": 39, "high_issue": True}, "probable"),
    ({"score": 60, "instruments": 39, "high_issue": True}, "candidate"),
    ({"score": 30, "instruments": 0, "crowd_only": True}, "unverified_crowd"),
    ({"score": 39, "instruments": 39, "n_reports": 0, "populated": True, "age_s": 400}, "instrument_only"),
    ({"score": 39, "instruments": 39, "n_reports": 0, "populated": True, "age_s": 30}, "candidate"),
    ({"score": 39, "instruments": 39, "n_reports": 0, "populated": False, "age_s": 400}, "candidate"),
])
def test_decide_state(kw, expected):
    args = {"crowd_only": False, "n_reports": 5, "populated": True, "age_s": 0, "high_issue": False, **kw}
    assert c.decide_state(**args) == expected


def test_alert_status_needs_confirmed_and_exposure_and_never_downgrades_approval():
    assert c.alert_status("confirmed", True, "none") == "pending_approval"
    assert c.alert_status("confirmed", False, "none") == "none"
    assert c.alert_status("probable", True, "pending_approval") == "none"
    assert c.alert_status("unverified_crowd", True, "none") == "none"
    assert c.alert_status("probable", True, "approved") == "approved"
