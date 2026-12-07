"""Step 2 - Associate: decide which inputs belong to the same event.

An event opens when at least 3 different stations record a P wave within
10 seconds of each other (one station alone is noise: a truck, a door).
Seismoscope records and citizen reports join the event if they happened
between 60 s before and 20 min after its origin, within 40 km of it.
Without any instrument, 8 or more reports within 5 min and 5 km still form
an event, but only as "unverified_crowd".
"""

from .. import config
from .locate import distance_km


def pick_clusters(p_picks: list[dict]) -> list[list[dict]]:
    """Groups of P picks from >= 3 stations within 10 s; each group keeps the earliest pick per station."""
    window = config.PICK_WINDOW_S * 1000
    ordered = sorted(p_picks, key=lambda p: (p["arrival_ms"], p["id"]))
    used, clusters = set(), []
    for seed in ordered:
        if seed["id"] in used:
            continue
        members = [p for p in ordered if p["id"] not in used and 0 <= p["arrival_ms"] - seed["arrival_ms"] <= window]
        first_per_station = {}
        for p in members:
            first_per_station.setdefault(p["station_code"], p)
        if len(first_per_station) >= config.MIN_STATIONS_FOR_EVENT:
            clusters.append(list(first_per_station.values()))
            used.update(p["id"] for p in members)
    return clusters


def in_attach_window(t_ms: int, origin_ms: int) -> bool:
    """True if t is between origin - 60 s and origin + 20 min."""
    return origin_ms - config.ATTACH_BEFORE_ORIGIN_S * 1000 <= t_ms <= origin_ms + config.ATTACH_AFTER_ORIGIN_S * 1000


def attachable(item: dict, event: dict, t_ms: int) -> bool:
    """A seismoscope record or report joins an event if it has a position, fits the time window and is within 40 km."""
    if item.get("lat") is None or item.get("lon") is None:
        return False
    if not in_attach_window(t_ms, event["origin_ms"]):
        return False
    return distance_km(item["lat"], item["lon"], event["lat"], event["lon"]) <= config.ATTACH_RADIUS_KM


def crowd_clusters(reports: list[dict]) -> list[list[dict]]:
    """Groups of >= 8 located reports [{id, lat, lon, t}] within 5 min and 5 km of the group's first report."""
    window = config.CROWD_WINDOW_S * 1000
    ordered = sorted((r for r in reports if r.get("lat") is not None), key=lambda r: (r["t"], r["id"]))
    used, clusters = set(), []
    for seed in ordered:
        if seed["id"] in used:
            continue
        members = [
            r for r in ordered
            if r["id"] not in used and 0 <= r["t"] - seed["t"] <= window
            and distance_km(r["lat"], r["lon"], seed["lat"], seed["lon"]) <= config.CROWD_RADIUS_KM
        ]
        if len(members) >= config.CROWD_MIN_REPORTS:
            clusters.append(members)
            used.update(r["id"] for r in members)
    return clusters
