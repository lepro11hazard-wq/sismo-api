"""Step 7 - Explain: why the score moved, and what evidence is missing or conflicting.

Score history: every time an event is re-scored, each component that changed
adds one line, such as "+25 instruments: 3 stations agree on the location".
Changes to the same component a few seconds apart are merged so the timeline
stays readable.

Evidence issues: a fresh list on every update of what is missing (no
seismoscope nearby, a station offline, a quarter that stayed silent) or
conflicting (people feel more than the instruments suggest, ash with no
instrument signal). A "high" issue lowers the event state one level until it
is resolved; a "low" issue is shown only.
"""

from .. import config
from .confidence import COMPONENTS

ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]


def roman(mmi: int) -> str:
    """MMI as a Roman numeral, the way intensity is usually written."""
    return ROMAN[min(12, max(1, int(round(mmi)))) - 1]


# --- score history ------------------------------------------------------------

def history_entries(old: dict | None, new: dict, reasons: dict, ms: int) -> list[dict]:
    """One entry per component whose points changed, with a running total score."""
    old = old or {}
    running = sum(old.get(k, 0) for k in COMPONENTS)
    out = []
    for k in COMPONENTS:
        delta = new.get(k, 0) - old.get(k, 0)
        if delta:
            running += delta
            out.append({"ms": ms, "score": running, "delta": delta, "component": k, "reason": reasons.get(k, "")})
    return out


def _key_moment(entry: dict) -> bool:
    """A station going offline always keeps its own line. (Citizen lines now carry a net summary,
    rejections included, so they fold like any other change.)"""
    return "went offline" in entry["reason"]


def append_history(history: list[dict], entries: list[dict]) -> list[dict]:
    """Add new entries. A change to a component within 10 s of that component's last change is folded
    into it (small ups and downs cancel out), so the timeline shows causes, not every recount."""
    out = [dict(h) for h in history]
    for e in entries:
        prev = next((h for h in reversed(out) if h["component"] == e["component"]), None)
        close = prev is not None and e["ms"] - prev["ms"] <= config.HISTORY_MERGE_S * 1000
        if close and not _key_moment(prev) and not _key_moment(e):
            prev.update(ms=e["ms"], score=e["score"], delta=prev["delta"] + e["delta"], reason=e["reason"])
            if prev["delta"] == 0:
                out.remove(prev)
        else:
            out.append(dict(e))
    running = 0
    for h in out:  # keep "score" a running total of the deltas, in timeline order
        running += h["delta"]
        h["score"] = running
    return out


# --- reason texts ---------------------------------------------------------------

def instruments_reason(n_stations: int, rms_s: float | None, uncertainty_km: float, newly_offline: list[str]) -> str:
    if newly_offline:
        return f"Station {', '.join(newly_offline)} went offline; location uncertainty grew to {uncertainty_km:.0f} km"
    if n_stations < config.MIN_STATIONS_FOR_EVENT:
        return f"Only {n_stations} station(s) online for this event"
    return f"{n_stations} stations agree on the location (RMS {rms_s:.2f} s)"


def scopes_reason(matching_names: list[str], n_near: int) -> str:
    """E.g. '5 of 5 nearby seismoscopes agree (Bokwango, Molyko, Ekona, Muea, Tiko)'."""
    if not matching_names:
        return "No nearby seismoscope reading matches the predicted intensity"
    verb = "agrees" if len(matching_names) == 1 else "agree"
    return f"{len(matching_names)} of {_n(n_near, 'nearby seismoscope')} {verb} ({', '.join(matching_names)})"


def citizens_reason(n_consistent: int, n_quarters: int, n_rejected: int = 0, n_merged: int = 0) -> str:
    """Net summary of the citizen evidence, e.g.
    '41 consistent reports from 6 quarters · 1 prank rejected · 2 duplicates merged'."""
    parts = [f"{_n(n_consistent, 'consistent report')} from {_n(n_quarters, 'quarter')}"]
    if n_rejected:
        parts.append(f"{_n(n_rejected, 'prank')} rejected")
    if n_merged:
        parts.append(f"{_n(n_merged, 'duplicate')} merged")
    return " · ".join(parts)


def _n(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def coherence_reason(mean_abs_residual: float) -> str:
    return f"Felt reports fit the expected fall-off with distance (average miss {mean_abs_residual:.1f} MMI)"


# --- evidence gaps and conflicts ---------------------------------------------------

def _issue(kind: str, severity: str, text: str, refs: list | None = None) -> dict:
    return {"kind": kind, "severity": severity, "text": text, "refs": refs or []}


def evidence_issues(*, crowd_only: bool, scopes_triggered_near: int, n_online_stations: int,
                    silent_quarters: list[str], offline_stations: list[tuple[str, int]],
                    crowd_median_residual: float | None, scope_conflicts: list[tuple[str, str]],
                    unsupported_signs: dict[str, int], too_early_ids: list[int],
                    silent_scopes: list[tuple[str, str, int]] = ()) -> list[dict]:
    """Apply the PRD 8.8 rules to the facts the engine gathered about one event."""
    issues = []
    if scopes_triggered_near == 0:
        issues.append(_issue("missing", "low", "No seismoscope confirmation near the epicenter"))
    for scope_id, name, mmi in silent_scopes:
        issues.append(_issue("missing", "low", f"{scope_id} {name} did not trigger (expected MMI {roman(mmi)})",
                             [scope_id]))
    if n_online_stations < config.MIN_STATIONS_FOR_EVENT:
        issues.append(_issue("missing", "high", f"Location from {n_online_stations} stations only, low accuracy"))
    for q in silent_quarters:
        issues.append(_issue("missing", "low", f"No reports yet from {q}", [q]))
    for code, minutes in offline_stations:
        issues.append(_issue("missing", "low", f"{code} offline for {minutes} min", [code]))
    if not crowd_only and crowd_median_residual is not None and crowd_median_residual >= config.CROWD_CONFLICT_LEVELS:
        issues.append(_issue("conflict", "high", "People report stronger shaking than instruments suggest"))
    for scope_id, name in scope_conflicts:
        issues.append(_issue("conflict", "low", f"{scope_id} {name} reading inconsistent with location", [scope_id]))
    for sign, n_people in unsupported_signs.items():
        issues.append(_issue("conflict", "high", f"{n_people} people report {sign}; no instrument signal", [sign]))
    if too_early_ids:
        issues.append(_issue("conflict", "low", f"{len(too_early_ids)} reports timed before the event started",
                             list(too_early_ids)))
    return issues


def has_high_issue(issues: list[dict]) -> bool:
    return any(i["severity"] == "high" for i in issues)
