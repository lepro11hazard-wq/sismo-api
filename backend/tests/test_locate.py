import math

import numpy as np
import pytest

from backend.app import config
from backend.app.fusion import locate as loc
from backend.app.util import load_data

STATIONS = load_data("stations.json")["stations"]
ORIGIN_MS = 1_700_000_000_000


def synthetic_picks(lat, lon, depth, codes=None, noise_s=0.0, seed=1):
    rng = np.random.default_rng(seed)
    noise = rng.uniform(-noise_s, noise_s, size=len(STATIONS))  # same noise per station whatever `codes` is
    picks = []
    for s, e in zip(STATIONS, noise):
        if codes and s["code"] not in codes:
            continue
        r = math.hypot(loc.distance_km(lat, lon, s["lat"], s["lon"]), depth)
        t = r / config.P_VELOCITY_KMS + e
        picks.append({"station_code": s["code"], "lat": s["lat"], "lon": s["lon"], "arrival_ms": ORIGIN_MS + int(t * 1000)})
    return picks


def test_distance_km_known_value():
    # 0.1 degree of latitude is about 11.1 km
    assert loc.distance_km(4.0, 9.0, 4.1, 9.0) == pytest.approx(11.12, abs=0.05)


def test_grid_search_recovers_noise_free_hypocenter():
    res = loc.grid_search(synthetic_picks(4.18, 9.27, 8))
    assert res["lat"] == pytest.approx(4.18, abs=0.006)
    assert res["lon"] == pytest.approx(9.27, abs=0.006)
    assert res["depth_km"] == pytest.approx(8, abs=2)
    assert abs(res["origin_ms"] - ORIGIN_MS) < 150
    assert res["rms_s"] < 0.05
    assert res["n_stations"] == 6


def test_grid_search_with_noise_stays_close_and_has_zone():
    res = loc.grid_search(synthetic_picks(4.18, 9.27, 8, noise_s=0.1))
    assert loc.distance_km(res["lat"], res["lon"], 4.18, 9.27) < 3
    assert res["uncertainty_km"] > 0
    assert res["zone_geojson"]["type"] == "Polygon"
    ring = res["zone_geojson"]["coordinates"][0]
    assert ring[0] == ring[-1] and len(ring) >= 4


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_station_offline_widens_zone(seed):
    six = loc.grid_search(synthetic_picks(4.18, 9.27, 8, noise_s=0.1, seed=seed))
    five = loc.grid_search(synthetic_picks(4.18, 9.27, 8, codes={"EKT", "ESU", "IDE", "BOJ", "MAL"}, noise_s=0.1, seed=seed))
    assert five["uncertainty_km"] > six["uncertainty_km"]


def test_zone_margin_is_prd_value_for_six_stations_and_grows():
    assert loc.zone_margin_s(6) == pytest.approx(config.UNCERTAINTY_RMS_MARGIN_S)
    assert loc.zone_margin_s(5) > loc.zone_margin_s(6)
    assert loc.zone_margin_s(3) > loc.zone_margin_s(4)


def test_grid_search_needs_three_stations():
    with pytest.raises(ValueError):
        loc.grid_search(synthetic_picks(4.18, 9.27, 8, codes={"EKT", "ESU"}))


def test_centroid_location_weights_by_mmi_and_floors_uncertainty():
    res = loc.centroid_location([(4.0, 9.0, 2), (4.2, 9.2, 6)])
    assert res["lat"] == pytest.approx(4.15)
    assert res["lon"] == pytest.approx(9.15)
    assert res["uncertainty_km"] >= config.FALLBACK_UNCERTAINTY_KM
    assert res["zone_geojson"]["type"] == "Polygon"


def test_centroid_location_empty_is_none():
    assert loc.centroid_location([]) is None


def test_convex_hull_of_square_drops_inner_point():
    hull = loc.convex_hull([(0, 0), (1, 0), (1, 1), (0, 1), (0.5, 0.5)])
    assert sorted(hull) == [(0, 0), (0, 1), (1, 0), (1, 1)]


def test_circle_geojson_radius():
    poly = loc.circle_geojson(4.0, 9.0, 5, n=12)
    lon, lat = poly["coordinates"][0][0]
    assert loc.distance_km(4.0, 9.0, lat, lon) == pytest.approx(5, rel=0.02)


def test_estimate_magnitude_inverts_amplitude_formula():
    def amp(r, m):
        return 10 ** (m - config.MAG_LOG_DIST * math.log10(r) - config.MAG_LIN_DIST * r - config.MAG_CONST)

    obs = [(amp(10, 3.4), 10), (amp(25, 3.4), 25)]
    assert loc.estimate_magnitude(obs) == pytest.approx(3.4, abs=0.05)
    assert loc.estimate_magnitude([]) is None
