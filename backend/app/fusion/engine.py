"""Step 8 - Engine: run the whole pipeline every time a new input arrives.

On each run we look at everything stored, in this order:
  1. station health - stations silent for 120 s go offline;
  2. normalize      - every report gets an MMI and a position;
  3. filters        - duplicates and rate-limited reports are merged;
  4. associate      - P picks from >= 3 stations within 10 s open an event,
                      a lone station's trigger is logged as noise;
  5. locate         - grid search with the online stations (centroid fallback);
  6. attach + check - seismoscopes and reports near the event in time and
                      space are compared with the predicted intensity;
  7. confidence     - score, breakdown, state and alert status;
  8. explain        - score history and evidence issues;
  9. trust          - reporter trust from their accepted/rejected history.
Reports that no instrument event explains can still form a crowd-only event.
The run is deterministic: running it twice on the same data changes nothing.

Story mode can pause the engine (inputs are stored and shown but not fused)
and can run it on a subset of sources (picks only, then picks + scopes, then
everything) so the audience sees the score build up step by step.
"""

import json
import logging
import math
from dataclasses import dataclass, field
from statistics import median

from sqlmodel import Session, select

from .. import config
from ..models import Event, Report, Reporter, SeismicPick, SeismoscopeRecord, Station
from ..util import load_data, now_ms as server_now
from . import associate, confidence, explain, filters, intensity, locate, normalize

log = logging.getLogger("sismo.engine")
_logged_noise: set[int] = set()

ALL_SOURCES = ("picks", "scopes", "reports")


@dataclass
class Gate:
    """Who may run the engine after an input. Story mode pauses it and holds notifications."""
    paused: bool = False
    hold_notifications: bool = False


GATE = Gate()


@dataclass
class Ctx:
    """Everything one engine run needs, loaded once."""
    clock: int
    stations: dict[str, Station]
    p_picks: list[SeismicPick]
    scopes: list[SeismoscopeRecord]
    reports: list[Report]
    trust: dict[str, float]
    merges: dict[int, dict]
    newly_offline: list[str]
    stations_changed: list[str]
    assigned: dict[int, int] = field(default_factory=dict)  # report id -> event id
    notifications: list[dict] = field(default_factory=list)


# --- 1-3: health, normalize, merges ---------------------------------------------------

def data_clock(session: Session, now: int | None) -> int:
    """Engine time: server time, or later if trusted instrument data runs ahead (fast simulator speeds)."""
    latest = [now or server_now()]
    latest += [s.last_heartbeat_ms for s in session.exec(select(Station)).all() if s.last_heartbeat_ms]
    latest += [p.arrival_ms for p in session.exec(select(SeismicPick)).all()]
    return max(latest)


def update_station_health(stations: list[Station], clock: int) -> list[str]:
    """Mark stations with no heartbeat for 120 s offline. Returns codes that just went offline."""
    went_offline = []
    for s in stations:
        silent = s.last_heartbeat_ms is None or clock - s.last_heartbeat_ms > config.STATION_OFFLINE_AFTER_S * 1000
        status = "offline" if silent else "online"
        if status == "offline" and s.status == "online":
            went_offline.append(s.code)
        s.status = status
    return went_offline


def normalize_reports(reports: list[Report]) -> None:
    """Fill MMI and position of each report in place (only missing values)."""
    for r in reports:
        out = normalize.normalize_report(r.model_dump())
        for key in ("mmi", "lat", "lon", "quarter", "sounds", "visible_signs"):
            if out.get(key) != getattr(r, key):
                setattr(r, key, out.get(key))


def _filter_view(r: Report) -> dict:
    return {"id": r.id, "phone_hash": r.phone_hash, "device_id": r.device_id, "device_ms": r.device_ms,
            "received_ms": r.received_ms, "visible_signs": r.visible_signs}


def load_context(session: Session, now: int | None, sources: tuple[str, ...] = ALL_SOURCES) -> Ctx:
    """Load stations, health and the chosen sources; normalize reports and find merges."""
    clock = data_clock(session, now)
    stations = session.exec(select(Station)).all()
    before = {s.code: s.status for s in stations}
    newly_offline = update_station_health(stations, clock)
    reports = session.exec(select(Report).order_by(Report.id)).all() if "reports" in sources else []
    normalize_reports(reports)
    return Ctx(
        clock=clock,
        stations={s.code: s for s in stations},
        p_picks=session.exec(select(SeismicPick).where(SeismicPick.phase == "P")).all() if "picks" in sources else [],
        scopes=session.exec(select(SeismoscopeRecord)).all() if "scopes" in sources else [],
        reports=reports,
        trust={r.phone_hash: r.trust for r in session.exec(select(Reporter)).all()},
        merges=filters.find_merges([_filter_view(r) for r in reports]),
        newly_offline=newly_offline,
        stations_changed=[s.code for s in stations if before[s.code] != s.status],
    )


# --- 4-5: associate and locate ----------------------------------------------------------

def _pick_view(p: SeismicPick, st: Station) -> dict:
    return {"id": p.id, "station_code": p.station_code, "arrival_ms": p.arrival_ms, "lat": st.lat, "lon": st.lon,
            "amplitude": p.amplitude}


def log_noise(ctx: Ctx) -> list[int]:
    """Lone-station triggers: logged once each, never turned into events."""
    ids = filters.single_station_noise([_pick_view(p, ctx.stations[p.station_code]) for p in ctx.p_picks])
    for pid in set(ids) - _logged_noise:
        log.info("noise: single-station trigger, pick %s", pid)
        _logged_noise.add(pid)
    return ids


def locate_cluster(ctx: Ctx, cluster: list[dict]) -> dict:
    """Grid search with the online stations; with fewer than 3, a provisional spot at the stations' centre."""
    online = [p for p in cluster if ctx.stations[p["station_code"]].status == "online"]
    if len(online) >= config.MIN_STATIONS_FOR_EVENT:
        loc = locate.grid_search(online)
        loc["stations"] = sorted(p["station_code"] for p in online)
        return loc
    return {
        "lat": sum(p["lat"] for p in cluster) / len(cluster),
        "lon": sum(p["lon"] for p in cluster) / len(cluster),
        "depth_km": None, "origin_ms": min(p["arrival_ms"] for p in cluster), "rms_s": None,
        "uncertainty_km": config.FALLBACK_UNCERTAINTY_KM, "zone_geojson": None, "n_stations": len(online),
        "method": "centroid", "stations": sorted(p["station_code"] for p in online),
    }


def magnitude_for(cluster: list[dict], ev: dict) -> float | None:
    """Approximate magnitude from P amplitudes and hypocentral distances."""
    obs = [(p["amplitude"], intensity.hypocentral_km(p["lat"], p["lon"], ev)) for p in cluster if p.get("amplitude")]
    return locate.estimate_magnitude(obs)


def find_event(events: list[Event], origin_ms: int, lat: float, lon: float, used: set[int]) -> Event | None:
    """Existing event this location updates: same origin (+/- 60 s), or a crowd event it now explains."""
    for e in events:
        if e.id in used:
            continue
        kind = (e.breakdown or {}).get("details", {}).get("kind")
        if kind == "instrument" and abs(e.origin_ms - origin_ms) <= config.EVENT_MATCH_S * 1000:
            return e
        if kind == "crowd" and associate.in_attach_window(e.origin_ms, origin_ms) \
                and locate.distance_km(e.lat, e.lon, lat, lon) <= config.ATTACH_RADIUS_KM:
            return e
    return None


def get_or_create_event(session: Session, ctx: Ctx, events: list[Event], used: set[int], loc: dict) -> Event:
    ev = find_event(events, loc["origin_ms"], loc["lat"], loc["lon"], used)
    if ev is None:
        ev = Event(origin_ms=loc["origin_ms"], lat=loc["lat"], lon=loc["lon"], created_ms=ctx.clock,
                   updated_ms=ctx.clock, breakdown={})
        session.add(ev)
        session.flush()
        events.append(ev)
    used.add(ev.id)
    return ev


# --- 6: attach and check seismoscopes ----------------------------------------------------

def scope_names() -> dict[str, str]:
    return {s["scope_id"]: s["name"] for s in load_data("seismoscopes.json")["seismoscopes"]}


def check_scopes(ctx: Ctx, ev: dict) -> dict:
    """Attach seismoscope records and compare each with the predicted intensity."""
    names, out = scope_names(), []
    for rec in ctx.scopes:
        if not associate.attachable(rec.model_dump(), ev, rec.recorded_ms):
            continue
        mmi = normalize.displacement_to_mmi(rec.peak_displacement_mm)
        pred = intensity.predicted_mmi(intensity.hypocentral_km(rec.lat, rec.lon, ev), ev["magnitude_est"] or 0)
        res = intensity.residual(mmi, pred)
        out.append({"id": rec.id, "scope_id": rec.scope_id, "name": names.get(rec.scope_id, rec.scope_id),
                    "lat": rec.lat, "lon": rec.lon, "mmi": mmi, "predicted_mmi": round(pred, 1), "residual": res, "label": intensity.classify(res),
                    "distance_km": round(locate.distance_km(rec.lat, rec.lon, ev["lat"], ev["lon"]), 1),
                    "simulated": rec.simulated})
    near = [s for s in out if s["distance_km"] <= config.SCOPE_RADIUS_KM]
    return {"records": out, "near": near, "matching": [s for s in near if s["label"] == "consistent"],
            "silent": silent_scopes(ev, {s["scope_id"] for s in out}) if ctx.scopes else []}


def silent_scopes(ev: dict, triggered: set[str]) -> list[tuple[str, str, int]]:
    """Seismoscopes within 25 km that should have recorded shaking (predicted MMI >= III) but sent nothing."""
    out = []
    for s in load_data("seismoscopes.json")["seismoscopes"]:
        if s["scope_id"] in triggered:
            continue
        if locate.distance_km(s["lat"], s["lon"], ev["lat"], ev["lon"]) > config.SCOPE_RADIUS_KM:
            continue
        pred = intensity.predicted_mmi(intensity.hypocentral_km(s["lat"], s["lon"], ev), ev["magnitude_est"] or 0)
        if pred >= config.SCOPE_EXPECTED_MMI:
            out.append((s["scope_id"], s["name"], int(round(pred))))
    return out


# --- 6: attach and check reports -------------------------------------------------------

def _reject_reason(r: Report, res: float, pred: float) -> str:
    where = r.quarter or f"{r.lat:.3f}, {r.lon:.3f}"
    side = "above" if res > 0 else "below"
    return (f"MMI {explain.roman(r.mmi)} reported at {where} is {abs(round(res))} levels {side} "
            f"the predicted intensity ({explain.roman(pred)}) for this event")


def judge_report(ctx: Ctx, r: Report, ev: dict) -> dict:
    """Status, reason, weight and residual of one attached, non-merged report."""
    if filters.is_too_early(r.device_ms, ev["origin_ms"]):
        return {"status": "flagged", "reason": "Device time is more than 60 s before the event started",
                "weight": 0.0, "residual": None, "label": "too_early"}
    if r.mmi is None:
        return {"status": "flagged", "reason": "No intensity could be read from this report",
                "weight": 0.0, "residual": None, "label": "no_mmi"}
    pred = intensity.predicted_mmi(intensity.hypocentral_km(r.lat, r.lon, ev), ev["magnitude_est"] or 0)
    res = intensity.residual(r.mmi, pred)
    label = intensity.classify(res)
    trust = ctx.trust.get(r.phone_hash, config.TRUST_START)
    if label == "outlier":
        return {"status": "rejected", "reason": _reject_reason(r, res, pred), "weight": 0.0, "residual": res,
                "label": label}
    reason = None if label == "consistent" else "Partly consistent with the predicted intensity (counts half)"
    return {"status": "accepted", "reason": reason, "weight": filters.report_weight(trust, intensity.consistency_factor(label)),
            "residual": res, "label": label}


def reports_for_event(ctx: Ctx, ev: dict) -> list[Report]:
    """Non-merged located reports in the event's time window (device or receive time) and radius."""
    out = []
    for r in ctx.reports:
        if r.id in ctx.merges or r.id in ctx.assigned:
            continue
        t_ok = any(associate.attachable(r.model_dump(), ev, t) for t in (filters.report_time(r.model_dump()), r.received_ms))
        if t_ok:
            out.append(r)
    return out


def apply_judgements(ctx: Ctx, event_id: int, reports: list[Report], ev: dict) -> list[dict]:
    """Write status/reason/weight on each report. Returns judgements with report info for scoring."""
    judged = []
    for r in reports:
        j = judge_report(ctx, r, ev)
        r.status, r.reason, r.weight, r.event_id = j["status"], j["reason"], j["weight"], event_id
        ctx.assigned[r.id] = event_id
        judged.append({**j, "report": r})
    return judged


def apply_merges(ctx: Ctx) -> None:
    """Merged reports follow the event of the report they were merged into."""
    for r in ctx.reports:
        m = ctx.merges.get(r.id)
        if m:
            r.status, r.reason, r.weight = "merged", m["reason"], 0.0
            r.event_id = ctx.assigned.get(m["merged_into"])


def release_unassigned(ctx: Ctx) -> None:
    """Reports no event explains go back to pending."""
    for r in ctx.reports:
        if r.id not in ctx.assigned and r.id not in ctx.merges:
            r.status, r.reason, r.weight, r.event_id = "pending", None, None, None


# --- 7-8: score, state, explanation -------------------------------------------------------

def silent_quarters(ctx: Ctx, ev: dict, judged: list[dict]) -> list[str]:
    """Quarters within 10 km that sent nothing, once 5 minutes have passed."""
    if ctx.clock - ev["origin_ms"] < config.NO_REPORTS_AFTER_S * 1000:
        return []
    heard = {j["report"].quarter for j in judged if j["status"] == "accepted"}
    return [q["name"] for q in load_data("quarters.json")["quarters"]
            if locate.distance_km(q["lat"], q["lon"], ev["lat"], ev["lon"]) <= config.POPULATED_QUARTER_RADIUS_KM
            and q["name"] not in heard]


def offline_stations(ctx: Ctx) -> list[tuple[str, int]]:
    return [(s.code, max(1, math.ceil((ctx.clock - (s.last_heartbeat_ms or ctx.clock)) / 60_000)))
            for s in sorted(ctx.stations.values(), key=lambda s: s.code) if s.status == "offline"]


def n_online(ctx: Ctx) -> int:
    return sum(1 for s in ctx.stations.values() if s.status == "online")


def populated(ev: dict) -> bool:
    return any(locate.distance_km(q["lat"], q["lon"], ev["lat"], ev["lon"]) <= config.POPULATED_QUARTER_RADIUS_KM
               for q in load_data("quarters.json")["quarters"])


def citizen_parts(judged: list[dict]) -> dict:
    """Numbers the citizen and coherence scores need."""
    considered = [j for j in judged if j["status"] in ("accepted", "rejected")]
    consistent = [j for j in considered if j["label"] == "consistent"]
    residuals = [j["residual"] for j in considered]
    return {
        "weights": [j["weight"] for j in considered if j["status"] == "accepted"],
        "n_consistent": len(consistent),
        "n_considered": len(considered),
        "quarters": {j["report"].quarter for j in consistent if j["report"].quarter},
        "residuals": residuals,
        "n_rejected": sum(1 for j in judged if j["status"] == "rejected"),
    }


def instrument_breakdown(loc: dict, scopes: dict, cp: dict) -> dict:
    return {
        "instruments": confidence.instrument_score(loc["n_stations"], loc["rms_s"]),
        "seismoscopes": confidence.scope_score(len(scopes["matching"]), len(scopes["near"])),
        "citizens": confidence.citizen_score(cp["weights"], cp["n_consistent"], cp["n_considered"]),
        "coherence": confidence.coherence_score(cp["residuals"]),
    }


def merged_count(ctx: Ctx, event_id: int) -> int:
    """Duplicates folded into a report that belongs to this event."""
    return sum(1 for m in ctx.merges.values() if ctx.assigned.get(m["merged_into"]) == event_id)


def instrument_reasons(ctx: Ctx, old: dict, loc: dict, scopes: dict, cp: dict, n_merged: int = 0) -> dict:
    prev_stations = set((old.get("details") or {}).get("stations", []))
    dropped = sorted(c for c in prev_stations - set(loc["stations"]) if ctx.stations[c].status == "offline")
    matching = [s["name"] for s in scopes["matching"]]
    mean_abs = sum(abs(r) for r in cp["residuals"]) / len(cp["residuals"]) if cp["residuals"] else 0.0
    return {
        "instruments": explain.instruments_reason(loc["n_stations"], loc["rms_s"], loc["uncertainty_km"], dropped),
        "seismoscopes": explain.scopes_reason(matching, len(scopes["near"])),
        "citizens": explain.citizens_reason(cp["n_consistent"], len(cp["quarters"]), cp["n_rejected"], n_merged),
        "coherence": explain.coherence_reason(mean_abs),
    }


def instrument_issues(ctx: Ctx, ev: dict, scopes: dict, judged: list[dict], cp: dict) -> list[dict]:
    return explain.evidence_issues(
        crowd_only=False,
        scopes_triggered_near=len(scopes["near"]),
        n_online_stations=n_online(ctx),
        silent_quarters=silent_quarters(ctx, ev, judged),
        offline_stations=offline_stations(ctx),
        crowd_median_residual=median(cp["residuals"]) if cp["residuals"] else None,
        scope_conflicts=[(s["scope_id"], s["name"]) for s in scopes["records"]
                         if abs(s["residual"]) >= config.SCOPE_CONFLICT_LEVELS],
        silent_scopes=scopes["silent"],
        unsupported_signs={},
        too_early_ids=[j["report"].id for j in judged if j["label"] == "too_early"],
    )


def save_event(ctx: Ctx, event: Event, fields: dict, breakdown: dict, reasons: dict, issues: list[dict],
               state: str, exposed: list[dict]) -> None:
    """Write the new score, history and issues onto the Event row (assigning new JSON objects)."""
    old = event.breakdown or {}
    entries = explain.history_entries(old, breakdown, reasons, ctx.clock)
    new_alert = confidence.alert_status(state, bool(exposed), event.alert_status)
    if new_alert == "pending_approval" and event.alert_status != "pending_approval":
        ctx.notifications.append({
            "type": "analyst_notification", "event_id": event.id,
            "text": f"Confirmed event · {confidence.total(breakdown)} · review and approve the alert",
        })
    for k, v in fields.items():
        setattr(event, k, v)
    event.breakdown = dict(breakdown)  # the four components + "details"
    event.confidence = confidence.total(breakdown)
    event.score_history = explain.append_history(event.score_history or [], entries)
    event.evidence_issues = issues
    event.state, event.alert_status, event.updated_ms = state, new_alert, ctx.clock


def score_instrument_event(session: Session, ctx: Ctx, event: Event, loc: dict, cluster: list[dict]) -> None:
    """Steps 6-8 for an event that instruments located."""
    ev = {"lat": loc["lat"], "lon": loc["lon"], "depth_km": loc["depth_km"], "origin_ms": loc["origin_ms"]}
    ev["magnitude_est"] = magnitude_for(cluster, ev)
    scopes = check_scopes(ctx, ev)
    judged = apply_judgements(ctx, event.id, reports_for_event(ctx, ev), ev)
    if loc["method"] == "centroid":
        loc = refine_centroid(loc, scopes, judged)
        ev.update(lat=loc["lat"], lon=loc["lon"])
    cp = citizen_parts(judged)
    breakdown = instrument_breakdown(loc, scopes, cp)
    issues = instrument_issues(ctx, ev, scopes, judged, cp)
    n_accepted = sum(1 for j in judged if j["status"] == "accepted")
    state = confidence.decide_state(confidence.total(breakdown), breakdown["instruments"], False, n_accepted,
                                    populated(ev), (ctx.clock - ev["origin_ms"]) / 1000, explain.has_high_issue(issues))
    exposed = intensity.exposed_quarters(ev)
    details = {"kind": "instrument", "method": loc["method"], "stations": loc["stations"], "rms_s": loc["rms_s"],
               "magnitude_note": "approximate", "scopes": scopes["records"], "exposed_quarters": exposed}
    fields = {"origin_ms": ev["origin_ms"], "lat": ev["lat"], "lon": ev["lon"], "depth_km": ev["depth_km"],
              "magnitude_est": ev["magnitude_est"], "uncertainty_km": loc["uncertainty_km"],
              "zone_geojson": loc["zone_geojson"], "n_stations": loc["n_stations"], "n_scopes": len(scopes["records"]),
              "n_reports": sum(1 for j in judged if j["status"] != "merged"),
              "simulated": all(ctx.stations[c].simulated for c in loc["stations"]) if loc["stations"] else True}
    reasons = instrument_reasons(ctx, event.breakdown or {}, loc, scopes, cp, merged_count(ctx, event.id))
    save_event(ctx, event, fields, {**breakdown, "details": details}, reasons, issues, state, exposed)


def refine_centroid(loc: dict, scopes: dict, judged: list[dict]) -> dict:
    """With < 3 online stations: intensity-weighted centroid of seismoscopes and accepted reports."""
    pts = [(s["lat"], s["lon"], s["mmi"]) for s in scopes["records"]]
    pts += [(j["report"].lat, j["report"].lon, j["report"].mmi) for j in judged if j["status"] == "accepted"]
    c = locate.centroid_location(pts)
    return {**loc, **c, "method": "centroid"} if c else loc


# --- crowd-only events --------------------------------------------------------------------

def crowd_candidates(ctx: Ctx) -> list[dict]:
    return [{"id": r.id, "lat": r.lat, "lon": r.lon, "t": filters.report_time(r.model_dump())}
            for r in ctx.reports if r.id not in ctx.assigned and r.id not in ctx.merges and r.lat is not None]


def score_crowd_event(session: Session, ctx: Ctx, events: list[Event], used: set[int], members: list[dict]) -> None:
    """Reports with no instrument support: unverified_crowd, never an alert."""
    by_id = {r.id: r for r in ctx.reports}
    reps = [by_id[m["id"]] for m in members]
    prior = {r.event_id for r in reps if r.event_id}
    event = next((e for e in events if e.id in prior and e.id not in used), None)
    loc = locate.centroid_location([(r.lat, r.lon, r.mmi or 1) for r in reps])
    origin = min(m["t"] for m in members)
    if event is None:
        event = Event(origin_ms=origin, lat=loc["lat"], lon=loc["lon"], created_ms=ctx.clock, updated_ms=ctx.clock,
                      breakdown={})
        session.add(event)
        session.flush()
        events.append(event)
    used.add(event.id)
    weights = []
    for r in reps:
        w = filters.report_weight(ctx.trust.get(r.phone_hash, config.TRUST_START), 1.0)
        r.status, r.reason, r.weight, r.event_id = "pending", "Crowd-only: waiting for instrument confirmation", w, event.id
        ctx.assigned[r.id] = event.id
        weights.append(w)
    signs = filters.visible_signs_for_analyst([_filter_view(r) for r in reps])
    people = {s: len({by_id[i].phone_hash or by_id[i].device_id or i for i in ids}) for s, ids in signs.items()}
    for s, n in people.items():
        ctx.notifications.append({"type": "analyst_notification", "event_id": event.id,
                                  "text": f"{n} people report {s} near {reps[0].quarter or 'the cluster'}"})
    breakdown = {"instruments": 0, "seismoscopes": 0, "citizens": confidence.citizen_score(weights, len(reps), len(reps)),
                 "coherence": 0}
    issues = explain.evidence_issues(
        crowd_only=True, scopes_triggered_near=0, n_online_stations=n_online(ctx), silent_quarters=[],
        offline_stations=offline_stations(ctx), crowd_median_residual=None, scope_conflicts=[],
        silent_scopes=[], unsupported_signs=people, too_early_ids=[])
    quarters = {r.quarter for r in reps if r.quarter}
    reasons = {"citizens": f"{len(reps)} reports from {len(quarters)} quarters with no instrument signal"}
    details = {"kind": "crowd", "method": "centroid", "stations": [], "rms_s": None, "visible_signs": signs}
    fields = {"origin_ms": origin, "lat": loc["lat"], "lon": loc["lon"], "depth_km": None, "magnitude_est": None,
              "uncertainty_km": loc["uncertainty_km"], "zone_geojson": loc["zone_geojson"], "n_stations": 0,
              "n_scopes": 0, "n_reports": len(reps), "simulated": all(r.simulated for r in reps)}
    save_event(ctx, event, fields, {**breakdown, "details": details}, reasons, issues, "unverified_crowd", [])


# --- 9: trust -------------------------------------------------------------------------------

def update_trust(session: Session, ctx: Ctx, events: list[Event]) -> None:
    """Recompute each reporter's trust from all their reports (so re-runs never double count)."""
    confirmed = {e.id for e in events if e.state == "confirmed"}
    counts: dict[str, list[int]] = {}
    for r in ctx.reports:
        if not r.phone_hash:
            continue
        c = counts.setdefault(r.phone_hash, [0, 0])
        c[0] += r.status == "accepted" and r.event_id in confirmed
        c[1] += r.status == "rejected"
    for phone_hash, (n_conf, n_rej) in counts.items():
        rep = session.get(Reporter, phone_hash) or Reporter(phone_hash=phone_hash)
        rep.n_confirmed, rep.n_rejected = n_conf, n_rej
        rep.trust = filters.trust_from_counts(n_conf, n_rej)
        session.add(rep)


# --- entry point ----------------------------------------------------------------------------

def run_after_input(session: Session, sources: tuple[str, ...] = ALL_SOURCES) -> dict | None:
    """Called after an input is committed (unless Story mode paused fusion). Errors never lose the input."""
    if GATE.paused:
        return None
    return run_safely(session, sources)


def run_safely(session: Session, sources: tuple[str, ...] = ALL_SOURCES) -> dict | None:
    try:
        return run(session, sources=sources)
    except Exception:  # noqa: BLE001 - logged; the stored input stays stored
        session.rollback()
        log.exception("fusion engine failed")
        return None


REPORT_KEYS = ("status", "reason", "event_id", "weight", "mmi", "lat", "lon", "quarter")


def _report_sig(r: Report) -> tuple:
    return tuple(getattr(r, k) for k in REPORT_KEYS)


def _event_sig(e: Event) -> str:
    return json.dumps(e.model_dump(exclude={"updated_ms"}), sort_keys=True, default=str)


def run(session: Session, now_ms: int | None = None, sources: tuple[str, ...] = ALL_SOURCES) -> dict:
    """Run the pipeline once on the chosen sources and commit.

    Returns what changed (so only that is broadcast), noise picks and analyst notifications.
    """
    reports_before = {r.id: _report_sig(r) for r in session.exec(select(Report)).all()} if "reports" in sources else {}
    ctx = load_context(session, now_ms, sources)
    noise = log_noise(ctx)
    events = session.exec(select(Event).order_by(Event.id)).all()
    events_before = {e.id: _event_sig(e) for e in events}
    used: set[int] = set()
    views = [_pick_view(p, ctx.stations[p.station_code]) for p in ctx.p_picks]
    for cluster in associate.pick_clusters(views):
        loc = locate_cluster(ctx, cluster)
        event = get_or_create_event(session, ctx, events, used, loc)
        score_instrument_event(session, ctx, event, loc, cluster)
    for members in associate.crowd_clusters(crowd_candidates(ctx)):
        score_crowd_event(session, ctx, events, used, members)
    apply_merges(ctx)
    release_unassigned(ctx)
    update_trust(session, ctx, events)
    events_changed = sorted(e.id for e in events if events_before.get(e.id) != _event_sig(e))
    reports_changed = sorted(r.id for r in ctx.reports if reports_before.get(r.id) != _report_sig(r))
    session.commit()
    return {"events": sorted(used), "events_changed": events_changed, "reports_changed": reports_changed,
            "stations_changed": ctx.stations_changed, "noise_pick_ids": noise,
            "notifications": ctx.notifications, "stations_offline": ctx.newly_offline}
