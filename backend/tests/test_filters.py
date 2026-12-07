import pytest

from backend.app import config
from backend.app.fusion import filters as f

MIN = 60_000


def rep(id, t, phone=None, device=None, signs=()):
    return {"id": id, "phone_hash": phone, "device_id": device, "device_ms": t, "received_ms": t,
            "visible_signs": list(signs)}


def test_report_time_prefers_device_time():
    assert f.report_time({"device_ms": 5, "received_ms": 9}) == 5
    assert f.report_time({"device_ms": None, "received_ms": 9}) == 9


def test_duplicate_same_phone_within_window_merges_into_first():
    out = f.find_merges([rep(1, 0, "a"), rep(2, 3 * MIN, "a"), rep(3, 4 * MIN, "b")])
    assert set(out) == {2}
    assert out[2]["merged_into"] == 1
    assert "Duplicate" in out[2]["reason"]


def test_duplicate_by_device_id():
    out = f.find_merges([rep(1, 0, device="d1"), rep(2, MIN, device="d1")])
    assert out[2]["merged_into"] == 1


def test_no_merge_after_window():
    assert f.find_merges([rep(1, 0, "a"), rep(2, 11 * MIN, "a")]) == {}


def test_rate_limit_catches_what_duplicate_rule_misses():
    # #1 at 0 min; #2, #3 at 9 and 9.5 min are duplicates of #1.
    # #4 at 10.5 min is > 10 min after #1 (no duplicate) but is the 3rd report in 10 min -> rate limit.
    rs = [rep(1, 0, "a"), rep(2, 9 * MIN, "a"), rep(3, int(9.5 * MIN), "a"), rep(4, int(10.5 * MIN), "a")]
    out = f.find_merges(rs)
    assert out[2]["merged_into"] == 1 and out[3]["merged_into"] == 1
    assert out[4]["merged_into"] == 1
    assert out[4]["reason"].startswith("Rate limit")


def test_is_too_early():
    origin = 1_000_000
    assert f.is_too_early(origin - 61_000, origin)
    assert not f.is_too_early(origin - 59_000, origin)
    assert not f.is_too_early(None, origin)


def test_report_weight_and_trust():
    assert f.report_weight(0.5, 1.0) == 0.5
    assert f.report_weight(0.8, 0.0) == 0.0
    assert f.trust_from_counts(0, 0) == pytest.approx(config.TRUST_START)
    assert f.trust_from_counts(2, 0) == pytest.approx(0.6)
    assert f.trust_from_counts(0, 1) == pytest.approx(0.35)
    assert f.trust_from_counts(0, 10) == config.TRUST_MIN
    assert f.trust_from_counts(100, 0) == config.TRUST_MAX


def test_visible_signs_need_three_independent_reporters():
    rs = [rep(1, 0, "a", signs=["ash"]), rep(2, 0, "a", signs=["ash"]), rep(3, 0, "b", signs=["ash", "gas"]),
          rep(4, 0, None, "d", signs=["ash"]), rep(5, 0, "c", signs=["gas"])]
    out = f.visible_signs_for_analyst(rs)
    assert set(out) == {"ash"}
    assert out["ash"] == [1, 2, 3, 4]


def test_single_station_noise():
    picks = [
        {"id": 1, "station_code": "MAL", "arrival_ms": 0},
        {"id": 2, "station_code": "MAL", "arrival_ms": 2_000},
        {"id": 3, "station_code": "EKT", "arrival_ms": 100_000},
        {"id": 4, "station_code": "BOJ", "arrival_ms": 105_000},
    ]
    assert f.single_station_noise(picks) == [1, 2]
