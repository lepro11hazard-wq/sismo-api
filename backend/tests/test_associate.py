from backend.app.fusion import associate as a

S = 1000
MIN = 60 * S


def pick(id, code, t):
    return {"id": id, "station_code": code, "arrival_ms": t}


def test_three_stations_within_10s_open_a_cluster_keeping_earliest_per_station():
    picks = [pick(1, "EKT", 0), pick(2, "MAL", 1 * S), pick(3, "EKT", 2 * S), pick(4, "BOJ", 3 * S)]
    clusters = a.pick_clusters(picks)
    assert len(clusters) == 1
    assert [p["id"] for p in clusters[0]] == [1, 2, 4]


def test_two_stations_are_not_enough_and_far_apart_picks_do_not_cluster():
    assert a.pick_clusters([pick(1, "EKT", 0), pick(2, "MAL", S)]) == []
    assert a.pick_clusters([pick(1, "EKT", 0), pick(2, "MAL", 11 * S), pick(3, "BOJ", 22 * S)]) == []


def test_two_separate_events():
    picks = [pick(i, c, t) for i, (c, t) in enumerate(
        [("EKT", 0), ("MAL", S), ("BOJ", 2 * S), ("EKT", 120 * S), ("MAL", 121 * S), ("IDE", 123 * S)])]
    assert len(a.pick_clusters(picks)) == 2


def test_in_attach_window():
    origin = 10 * MIN
    assert a.in_attach_window(origin - 59 * S, origin)
    assert not a.in_attach_window(origin - 61 * S, origin)
    assert a.in_attach_window(origin + 19 * MIN, origin)
    assert not a.in_attach_window(origin + 21 * MIN, origin)


def test_attachable_needs_time_place_and_position():
    ev = {"lat": 4.18, "lon": 9.27, "origin_ms": 10 * MIN}
    near = {"lat": 4.15, "lon": 9.29, "t": 10 * MIN + 30 * S}
    far = {"lat": 4.6, "lon": 9.27, "t": 10 * MIN + 30 * S}
    late = {"lat": 4.15, "lon": 9.29, "t": 40 * MIN}
    nopos = {"lat": None, "lon": None, "t": 10 * MIN}
    assert a.attachable(near, ev, near["t"])
    assert not a.attachable(far, ev, far["t"])
    assert not a.attachable(late, ev, late["t"])
    assert not a.attachable(nopos, ev, nopos["t"])


def rep(id, t, lat=4.15, lon=9.28):
    return {"id": id, "lat": lat, "lon": lon, "t": t}


def test_crowd_cluster_needs_eight_reports_in_5min_and_5km():
    reports = [rep(i, i * 20 * S) for i in range(8)]
    clusters = a.crowd_clusters(reports)
    assert len(clusters) == 1 and len(clusters[0]) == 8
    assert a.crowd_clusters(reports[:7]) == []


def test_crowd_cluster_ignores_far_or_late_reports():
    reports = [rep(i, i * S) for i in range(7)] + [rep(7, 10 * MIN), rep(8, S, lat=4.4)]
    assert a.crowd_clusters(reports) == []
