"""Step 3 - Locate: find where and when the shaking started.

Grid search: we try every point of a 3-D grid under Mount Cameroon. For each
point we compute how long a P wave would take to reach each station at a
constant speed. If the event started there, "observed arrival - travel time"
should give the same origin time at every station. The point where those
origin times agree best (smallest RMS residual) is the epicenter. All points
almost as good (within 0.15 s) form the uncertainty zone drawn on the map.

With fewer than 3 stations, we fall back to an intensity-weighted centroid
of seismoscopes and accepted reports, with at least 8 km uncertainty.
"""

import math
from functools import lru_cache

import numpy as np

from .. import config

EARTH_RADIUS_KM = 6371.0


def distance_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km (haversine). Works on numbers or NumPy arrays."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(np.asarray(lon2) - np.asarray(lon1))
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    d = 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))
    return float(d) if np.ndim(d) == 0 else d


@lru_cache
def _grid() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Latitudes, longitudes and depths of the search grid (from config)."""
    step = config.GRID_STEP_DEG
    lats = np.arange(config.GRID_LAT[0], config.GRID_LAT[1] + step / 2, step)
    lons = np.arange(config.GRID_LON[0], config.GRID_LON[1] + step / 2, step)
    depths = np.arange(config.GRID_DEPTH_KM[0], config.GRID_DEPTH_KM[1] + 0.001, config.GRID_DEPTH_STEP_KM)
    return lats, lons, depths


def _rms_cube(picks: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    """RMS residual (s) and best origin offset (s) for every grid cell [lat, lon, depth]."""
    lats, lons, depths = _grid()
    t0 = min(p["arrival_ms"] for p in picks)
    obs = np.array([(p["arrival_ms"] - t0) / 1000 for p in picks])  # (S,)
    la, lo = np.meshgrid(lats, lons, indexing="ij")
    epi = np.stack([distance_km(la, lo, p["lat"], p["lon"]) for p in picks], axis=-1)  # (LAT, LON, S)
    hypo = np.sqrt(epi[:, :, None, :] ** 2 + depths[None, None, :, None] ** 2)  # (LAT, LON, D, S)
    origin = (obs - hypo / config.P_VELOCITY_KMS).mean(axis=-1)  # (LAT, LON, D)
    resid = obs - hypo / config.P_VELOCITY_KMS - origin[..., None]
    return np.sqrt((resid ** 2).mean(axis=-1)), origin


def convex_hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Smallest convex polygon around the points (Andrew's monotone chain), counter-clockwise."""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def circle_geojson(lat: float, lon: float, radius_km: float, n: int = 32) -> dict:
    """GeoJSON polygon approximating a circle of radius_km around a point."""
    dlat = radius_km / 111.32
    dlon = radius_km / (111.32 * math.cos(math.radians(lat)))
    ring = [
        [round(lon + dlon * math.cos(2 * math.pi * i / n), 5), round(lat + dlat * math.sin(2 * math.pi * i / n), 5)]
        for i in range(n)
    ]
    return {"type": "Polygon", "coordinates": [ring + [ring[0]]]}


def _zone(lat: float, lon: float, cells: list[tuple[float, float]]) -> tuple[dict, float]:
    """Uncertainty polygon (convex hull of good cells, padded by half a cell) and its radius in km."""
    half = config.GRID_STEP_DEG / 2
    padded = [(x + dx, y + dy) for x, y in cells for dx in (-half, half) for dy in (-half, half)]
    hull = convex_hull([(round(lo_, 5), round(la_, 5)) for la_, lo_ in padded])
    ring = [[x, y] for x, y in hull]
    radius = max(distance_km(lat, lon, la_, lo_) for la_, lo_ in padded)
    return {"type": "Polygon", "coordinates": [ring + [ring[0]]]}, round(radius, 2)


def zone_margin_s(n_stations: int) -> float:
    """How much worse than the best fit a cell may be and still sit in the uncertainty zone.

    With few spare stations (stations minus the 4 unknowns) the best fit is less
    trustworthy, so the margin grows and the zone widens.
    """
    spare = n_stations - 4 if n_stations > 4 else 0.5 ** (5 - n_stations)  # 4 -> 0.5, 3 -> 0.25
    return config.UNCERTAINTY_RMS_MARGIN_S * math.sqrt(config.ZONE_REFERENCE_SPARE_STATIONS / spare)


def grid_search(picks: list[dict]) -> dict:
    """Locate from P picks [{station_code, lat, lon, arrival_ms}] of >= 3 distinct online stations."""
    if len({p["station_code"] for p in picks}) < config.MIN_STATIONS_FOR_EVENT:
        raise ValueError("grid search needs at least 3 stations")
    rms, origin = _rms_cube(picks)
    i, j, k = np.unravel_index(np.argmin(rms), rms.shape)
    lats, lons, depths = _grid()
    best = float(rms[i, j, k])
    good = rms.min(axis=2) <= best + zone_margin_s(len(picks))
    cells = [(float(lats[a]), float(lons[b])) for a, b in zip(*np.nonzero(good))]
    lat, lon = round(float(lats[i]), 4), round(float(lons[j]), 4)
    zone, radius = _zone(lat, lon, cells)
    t0 = min(p["arrival_ms"] for p in picks)
    return {
        "lat": lat,
        "lon": lon,
        "depth_km": float(depths[k]),
        "origin_ms": t0 + int(round(float(origin[i, j, k]) * 1000)),
        "rms_s": round(best, 3),
        "uncertainty_km": radius,
        "zone_geojson": zone,
        "n_stations": len({p["station_code"] for p in picks}),
        "method": "grid_search",
    }


def centroid_location(points: list[tuple[float, float, float]]) -> dict | None:
    """Fallback location: MMI-weighted mean of (lat, lon, mmi) points, uncertainty at least 8 km."""
    if not points:
        return None
    arr = np.array(points, dtype=float)
    w = np.clip(arr[:, 2], 1, None)
    lat, lon = float(np.average(arr[:, 0], weights=w)), float(np.average(arr[:, 1], weights=w))
    spread = float(distance_km(lat, lon, arr[:, 0], arr[:, 1]).max()) if len(arr) > 1 else 0.0
    radius = round(max(config.FALLBACK_UNCERTAINTY_KM, spread), 2)
    return {
        "lat": round(lat, 4),
        "lon": round(lon, 4),
        "depth_km": None,
        "uncertainty_km": radius,
        "zone_geojson": circle_geojson(lat, lon, radius),
        "method": "centroid",
    }


def estimate_magnitude(observations: list[tuple[float, float]]) -> float | None:
    """Approximate magnitude from (P amplitude mm, hypocentral km) pairs, Richter-style. Labelled approximate."""
    mags = [
        math.log10(a) + config.MAG_LOG_DIST * math.log10(r) + config.MAG_LIN_DIST * r + config.MAG_CONST
        for a, r in observations
        if a and a > 0 and r > 0
    ]
    return round(float(np.median(mags)), 1) if mags else None
