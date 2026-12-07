"""Step 5 - Filters: keep pranks, repeats and noise from moving the score.

- The same phone or device sending again within 10 minutes is merged into
  its first report, and more than 2 reports per phone in 10 minutes are
  merged (rate limit), so one person cannot vote many times.
- A report timed more than 60 s before the event began is flagged.
- Each report counts with weight = reporter trust x how well it fits.
  Trust rises a little when a person's report matches a confirmed event and
  drops more when a report is rejected.
- Ash, gas, glow or rockfall seen by 3 or more different people always goes
  to the analyst.
- A station that triggers alone (no other station within 10 s) is noise.
"""

from .. import config


def report_time(r: dict) -> int:
    """When the person felt it: device time if we have it (offline-synced), else receive time."""
    return r.get("device_ms") or r["received_ms"]


def _same_sender(a: dict, b: dict) -> bool:
    return bool(
        (a.get("phone_hash") and a.get("phone_hash") == b.get("phone_hash"))
        or (a.get("device_id") and a.get("device_id") == b.get("device_id"))
    )


def find_merges(reports: list[dict]) -> dict[int, dict]:
    """Reports to merge: {id: {merged_into, reason}}. Applies duplicate rule, then rate limit."""
    dup_ms, rate_ms = config.DUPLICATE_WINDOW_S * 1000, config.RATE_LIMIT_WINDOW_S * 1000
    ordered = sorted(reports, key=lambda r: (report_time(r), r["id"]))
    merges, kept = {}, []
    for i, r in enumerate(ordered):
        t = report_time(r)
        first = next((k for k in kept if _same_sender(k, r) and t - report_time(k) <= dup_ms), None)
        if first:
            merges[r["id"]] = {"merged_into": first["id"],
                               "reason": f"Duplicate of report #{first['id']} (same sender within 10 min)"}
            continue
        recent = [p for p in ordered[:i] if _same_sender(p, r) and t - report_time(p) <= rate_ms]
        if len(recent) >= config.RATE_LIMIT_REPORTS:
            target = merges.get(recent[0]["id"], {}).get("merged_into", recent[0]["id"])
            merges[r["id"]] = {"merged_into": target,
                               "reason": f"Rate limit: more than {config.RATE_LIMIT_REPORTS} reports in 10 min"}
            continue
        kept.append(r)
    return merges


def is_too_early(device_ms: int | None, origin_ms: int) -> bool:
    """True if the device says it was felt more than 60 s before the event started."""
    return device_ms is not None and device_ms < origin_ms - config.ATTACH_BEFORE_ORIGIN_S * 1000


def report_weight(trust: float, consistency: float) -> float:
    """How much one report counts: reporter trust x consistency (0, 0.5 or 1)."""
    return round(trust * consistency, 3)


def trust_from_counts(n_confirmed: int, n_rejected: int) -> float:
    """Reporter trust: start 0.5, +0.05 per confirmed match, -0.15 per rejection, clamped 0.05-1."""
    t = config.TRUST_START + config.TRUST_CONFIRM_DELTA * n_confirmed + config.TRUST_REJECT_DELTA * n_rejected
    return round(min(config.TRUST_MAX, max(config.TRUST_MIN, t)), 3)


def _sender_key(r: dict) -> str:
    return r.get("phone_hash") or r.get("device_id") or f"report-{r['id']}"


def visible_signs_for_analyst(reports: list[dict]) -> dict[str, list[int]]:
    """Signs (ash, gas, glow, rockfall) reported by >= 3 different people: {sign: report ids}."""
    out = {}
    signs = {s for r in reports for s in (r.get("visible_signs") or [])}
    for sign in sorted(signs):
        with_sign = [r for r in reports if sign in (r.get("visible_signs") or [])]
        if len({_sender_key(r) for r in with_sign}) >= config.VISIBLE_SIGNS_MIN_REPORTERS:
            out[sign] = sorted(r["id"] for r in with_sign)
    return out


def single_station_noise(picks: list[dict]) -> list[int]:
    """Ids of P picks with no pick from another station within 10 s: logged as noise, no event."""
    window = config.PICK_WINDOW_S * 1000
    return [
        p["id"] for p in picks
        if not any(q["station_code"] != p["station_code"] and abs(q["arrival_ms"] - p["arrival_ms"]) <= window
                   for q in picks)
    ]
