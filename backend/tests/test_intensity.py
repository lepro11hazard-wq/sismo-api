import pytest

from backend.app import config
from backend.app.fusion import intensity as it

EV = {"lat": 4.18, "lon": 9.27, "depth_km": 8.0, "magnitude_est": 3.4}


def test_predicted_mmi_falls_with_distance_and_is_clamped():
    near, far = it.predicted_mmi(5, 3.4), it.predicted_mmi(50, 3.4)
    assert near > far
    assert it.predicted_mmi(0.1, 9) == 12
    assert it.predicted_mmi(10_000, 1) == 1
    assert it.predicted_mmi(10, 3.4) == pytest.approx(config.ATTEN_A + config.ATTEN_B * 3.4 - config.ATTEN_C)


def test_hypocentral_km_includes_depth():
    assert it.hypocentral_km(4.18, 9.27, EV) == pytest.approx(8.0)


def test_residual_and_classes():
    assert it.residual(6, 3.2) == pytest.approx(2.8)
    assert it.classify(1.5) == "consistent"
    assert it.classify(-1.4) == "consistent"
    assert it.classify(2.0) == "partly_consistent"
    assert it.classify(2.6) == "outlier"
    assert it.classify(-2.6) == "outlier"


def test_consistency_factor():
    assert it.consistency_factor("consistent") == 1.0
    assert it.consistency_factor("partly_consistent") == config.PARTLY_CONSISTENT_FACTOR
    assert it.consistency_factor("outlier") == 0.0


def test_limbe_prank_is_outlier_for_buea_tremor():
    r = it.hypocentral_km(4.016, 9.211, EV)
    assert it.classify(it.residual(6, it.predicted_mmi(r, 3.4))) == "outlier"


def test_exposed_quarters_sorted_by_intensity():
    exposed = it.exposed_quarters(EV)
    names = [q["name"] for q in exposed]
    assert "Molyko" in names and "Idenau" not in names
    mmis = [q["predicted_mmi"] for q in exposed]
    assert mmis == sorted(mmis, reverse=True)
    assert all(m >= config.ALERT_MIN_MMI for m in mmis)


def test_exposed_quarters_without_magnitude_is_empty():
    assert it.exposed_quarters({**EV, "magnitude_est": None}) == []
