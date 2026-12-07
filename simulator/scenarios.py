"""Scenario definitions (PRD section 9). Every value produced here is SIMULATED.

A scenario is a function (start_ms, rng) -> list of Action, sorted by time.
Each Action is one HTTP POST the simulator makes `t_s` seconds after start
(at speed 1). Physics uses the same placeholder constants as the backend
(config.py) so the fusion engine can recover the event in M2.
"""

import math
from dataclasses import dataclass, field

import numpy as np

from backend.app import config
from backend.app.util import load_data


@dataclass(order=True)
class Action:
    t_s: float
    path: str = field(compare=False)
    payload: object = field(compare=False)
    label: str = field(default="", compare=False)


# --- small physics helpers (simulator only) ---------------------------------

def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km (haversine)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def hypo_km(lat: float, lon: float, ev: dict) -> float:
    return math.hypot(distance_km(lat, lon, ev["lat"], ev["lon"]), ev["depth_km"])


def predicted_mmi(r_km: float, mag: float) -> float:
    return config.ATTEN_A + config.ATTEN_B * mag - config.ATTEN_C * math.log10(max(r_km, 1.0))


def amplitude_mm(r_km: float, mag: float) -> float:
    log_a = mag - config.MAG_LOG_DIST * math.log10(r_km) - config.MAG_LIN_DIST * r_km - config.MAG_CONST
    return 10 ** log_a


def displacement_for_mmi(mmi: int) -> float:
    """Middle of the displacement bin that maps to this MMI in the config lookup."""
    table = config.SCOPE_DISPLACEMENT_TO_MMI
    for i, (lo, m) in enumerate(table):
        if m == mmi:
            hi = table[i + 1][0] if i + 1 < len(table) else lo * 2
            return math.sqrt(lo * hi)
    return table[0][0] if mmi < table[0][1] else table[-1][0] * 1.5


def answers_for_mmi(mmi: int) -> dict:
    """Plain-question answers a citizen feeling this MMI would give (PRD 8.1)."""
    return {
        "felt": mmi >= 2,
        "hanging_objects_swung": mmi >= 4,
        "woke_or_objects_fell": mmi >= 5,
        "hard_to_stand": mmi >= 6,
        "damage": mmi >= 7,
    }


def fake_phone(rng: np.random.Generator) -> str:
    return "+2376" + "".join(str(d) for d in rng.integers(0, 10, size=8))


# --- scenario 1: buea_tremor --------------------------------------------------

BUEA_QUARTERS = ["Molyko", "Bokwango", "Great Soppo", "Bonduma", "Mile 16", "Muea"]
LATE_REPORTS = (7, 19, 31)  # indexes of the 3 offline-synced reports


def _heartbeats(start_ms: int, stations: list[dict], times: list[float]) -> list[Action]:
    return [
        Action(t, "/api/seismic/heartbeat", {"station_code": s["code"], "ts_ms": start_ms + int(t * 1000)}, "heartbeat")
        for t in times
        for s in stations
    ]


PICK_NOISE_S = 0.1  # SIMULATED picking error, 1 sigma


def _picks(ev: dict, origin_t: float, stations: list[dict], rng) -> list[Action]:
    """P and S picks at every station, with picking noise: Gaussian, sigma 0.1 s (clipped at 3 sigma).

    Uniform +/-0.1 s noise has a sigma of only 0.058 s, and the grid search absorbs part of it,
    which gave an unrealistically perfect RMS of ~0.04 s."""
    out = []
    vs = config.P_VELOCITY_KMS / config.VP_VS_RATIO
    for s in stations:
        r = hypo_km(s["lat"], s["lon"], ev)
        for phase, v in (("P", config.P_VELOCITY_KMS), ("S", vs)):
            travel = r / v + float(np.clip(rng.normal(0, PICK_NOISE_S), -3 * PICK_NOISE_S, 3 * PICK_NOISE_S))
            pick = {
                "station_code": s["code"],
                "phase": phase,
                "arrival_ms": ev["origin_ms"] + int(travel * 1000),
                "amplitude": round(amplitude_mm(r, ev["mag"]) * (1 if phase == "P" else 2.5), 5),
                "frequency_hz": round(float(rng.uniform(3, 8)), 2),
                "simulated": True,
            }
            out.append(Action(origin_t + travel + 0.5, "/api/seismic/picks", [pick], f"pick {s['code']} {phase}"))
    return out


SILENT_SCOPES = {"SC-03"}  # Limbe stays silent in the Buea tremor: shows a "missing" evidence issue


def _scopes(ev: dict, origin_t: float, rng) -> list[Action]:
    """Records from every seismoscope within 25 km, nearest first, except the silent SC-03 Limbe."""
    scopes = sorted(
        (s for s in load_data("seismoscopes.json")["seismoscopes"]
         if s["scope_id"] not in SILENT_SCOPES and distance_km(s["lat"], s["lon"], ev["lat"], ev["lon"]) <= 25),
        key=lambda s: hypo_km(s["lat"], s["lon"], ev))
    out = []
    for i, s in enumerate(scopes):
        mmi = int(round(predicted_mmi(hypo_km(s["lat"], s["lon"], ev), ev["mag"])))
        rec = {
            "scope_id": s["scope_id"], "lat": s["lat"], "lon": s["lon"],
            "peak_displacement_mm": round(displacement_for_mmi(mmi) * float(rng.uniform(0.85, 1.15)), 3),
            "direction_deg": round(float(rng.uniform(0, 360)), 1),
            "recorded_ms": ev["origin_ms"] + 3000,
            "simulated": True,
        }
        out.append(Action(origin_t + 10 + 3 * i, "/api/seismoscope", rec, f"scope {s['scope_id']}"))
    return out


def _citizen_report(ev: dict, quarter: dict, source: str, rng) -> tuple[dict, int]:
    """One felt report near a quarter. Returns (payload, delay after origin in s)."""
    lat = quarter["lat"] + float(rng.normal(0, 0.004))
    lon = quarter["lon"] + float(rng.normal(0, 0.004))
    mmi = int(np.clip(round(predicted_mmi(hypo_km(lat, lon, ev), ev["mag"]) + rng.uniform(-1, 1)), 2, 8))
    delay = int(rng.uniform(10, 80))
    p = {
        "source": source,
        "phone": fake_phone(rng),
        "quarter": quarter["name"],
        "device_ms": ev["origin_ms"] + delay * 1000,
        "sounds": bool(mmi >= 4 and rng.random() < 0.5),
        "language": str(rng.choice(["en", "fr", "pcm"])),
        "simulated": True,
    }
    if source == "web":
        p["device_id"] = "dev-" + "".join(rng.choice(list("0123456789abcdef"), size=8))
        p["answers"] = answers_for_mmi(mmi)
        if rng.random() < 0.6:  # GPS allowed
            p["lat"], p["lon"] = round(lat, 5), round(lon, 5)
    else:
        level = int(np.clip(mmi - 1, 1, 5))
        p["raw_text"] = f"Q {level} {quarter['name'].upper()}" + (" RUMBLE" if p["sounds"] else "")
    return p, delay


def _reports(ev: dict, origin_t: float, rng) -> list[Action]:
    """45 felt reports (web, SMS, USSD), 3 offline-synced, 2 duplicates, 1 prank, 2 with a clock before the event."""
    quarters = {q["name"]: q for q in load_data("quarters.json")["quarters"]}
    out, payloads = [], []
    for i in range(45):
        q = quarters[BUEA_QUARTERS[i % len(BUEA_QUARTERS)]]
        source = "web" if i % 3 else ("ussd" if i % 6 == 0 else "sms")
        p, delay = _citizen_report(ev, q, source, rng)
        late = i in LATE_REPORTS  # offline-synced: device time early, received at the end
        if late:  # felt early, phone was offline, synced ~1 min later
            p["device_ms"] = ev["origin_ms"] + int(rng.uniform(10, 30) * 1000)
        t = 86 + LATE_REPORTS.index(i) if late else origin_t + delay
        payloads.append((t, p))
        out.append(Action(t, "/api/reports", p, "report (offline-synced)" if late else f"report {p['source']}"))
    for t, p in payloads[1:3]:  # duplicates: same phone/device resend a little later
        dup = {**p, "device_ms": p["device_ms"] + 8_000}
        out.append(Action(t + 8, "/api/reports", dup, "report (duplicate)"))
    prank = {
        "source": "sms", "phone": fake_phone(rng), "quarter": "Limbe", "raw_text": "Q 5 LIMBE",
        "device_ms": ev["origin_ms"] + 35_000, "simulated": True,
    }
    out.append(Action(origin_t + 35, "/api/reports", prank, "report (prank)"))
    for k, (quarter, before_s) in enumerate((("Molyko", 90), ("Great Soppo", 150))):
        # Phone clock wrong: says it was felt before the event began -> flagged, shows a "conflict" issue
        early = {
            "source": "web", "phone": fake_phone(rng), "device_id": f"dev-clock{k}", "quarter": quarter,
            "answers": answers_for_mmi(4), "device_ms": ev["origin_ms"] - before_s * 1000, "simulated": True,
        }
        out.append(Action(origin_t + 25 + 20 * k, "/api/reports", early, "report (clock before event)"))
    return out


BUEA_EVENT = {"lat": 4.18, "lon": 9.27, "depth_km": 8.0, "mag": 3.4}


def _tremor(start_ms: int, rng: np.random.Generator, silent_station: str | None = None) -> list[Action]:
    """The Buea tremor; optionally one station's last heartbeat is 95 s old at start and never renewed."""
    origin_t = 5.0
    ev = {**BUEA_EVENT, "origin_ms": start_ms + int(origin_t * 1000)}
    stations = load_data("stations.json")["stations"]
    alive = [s for s in stations if s["code"] != silent_station]
    actions = _heartbeats(start_ms, alive, [0, 30, 60, 89])
    if silent_station:
        # Last heartbeat 95 s before start: the station still counts as online for its picks
        # (~10 s in), then passes the 120 s limit at ~25 s and goes offline.
        actions.append(Action(0, "/api/seismic/heartbeat",
                              {"station_code": silent_station, "ts_ms": start_ms - 95_000}, "heartbeat"))
    actions += _picks(ev, origin_t, stations, rng) + _scopes(ev, origin_t, rng) + _reports(ev, origin_t, rng)
    return sorted(actions)


def buea_tremor(start_ms: int, rng: np.random.Generator) -> list[Action]:
    """1. M~3.4 tremor at 4.18 N, 9.27 E, 8 km deep, played out over ~90 s."""
    return _tremor(start_ms, rng)


def station_down(start_ms: int, rng: np.random.Generator) -> list[Action]:
    """3. The Buea tremor while BAK stops sending heartbeats: BAK goes offline at ~25 s, the zone widens."""
    return _tremor(start_ms, rng, silent_station="BAK")


def prank_flood(start_ms: int, rng: np.random.Generator) -> list[Action]:
    """2. 30 SMS reports from 12 phones around Molyko, no instruments; 3 people claim ash. ~70 s."""
    stations = load_data("stations.json")["stations"]
    actions = _heartbeats(start_ms, stations, [0, 30, 60])
    phones = [fake_phone(rng) for _ in range(12)]
    for i in range(30):
        quarter = ["Molyko", "Bonduma"][i % 2]
        level = int(rng.choice([4, 5]))
        ash = i < 3  # the first three senders also claim ash
        text = f"Q {level} {quarter.upper()}" + (" ASH" if ash else "")
        t = 5 + 2 * i
        payload = {"source": "sms", "phone": phones[i % len(phones)], "quarter": quarter, "raw_text": text,
                   "device_ms": start_ms + int(t * 1000), "simulated": True}
        actions.append(Action(t, "/api/reports", payload, "report (flood)"))
    return sorted(actions)


def truck_noise(start_ms: int, rng: np.random.Generator) -> list[Action]:
    """4. A heavy truck passes MAL: two P triggers at one station only, nobody feels anything. ~30 s."""
    stations = load_data("stations.json")["stations"]
    actions = _heartbeats(start_ms, stations, [0, 25])
    for i, t in enumerate((10.0, 13.5)):
        pick = {"station_code": "MAL", "phase": "P", "arrival_ms": start_ms + int(t * 1000),
                "amplitude": round(float(rng.uniform(0.0005, 0.001)), 5), "frequency_hz": 18.0, "simulated": True}
        actions.append(Action(t + 0.5, "/api/seismic/picks", [pick], f"pick MAL P (truck {i + 1})"))
    return sorted(actions)


SCENARIOS = {
    "buea_tremor": buea_tremor,
    "prank_flood": prank_flood,
    "station_down": station_down,
    "truck_noise": truck_noise,
}
