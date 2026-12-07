"""Step 6 - Confidence: one 0-100 score that always comes with its parts.

  Instruments  /40  how many stations agree on the location, and how well
  Seismoscopes /20  share of nearby seismoscopes that recorded matching shaking
  Citizens     /30  how many trusted, consistent people felt it
  Coherence    /10  how well felt reports follow the expected fall-off with distance

The total sets the state: >= 80 confirmed (only with real instrument support),
50-79 probable, below 50 candidate. Reports with no instruments at all give
unverified_crowd. A confirmed event that exposes people asks a human to
approve the alert; nothing is ever sent automatically.
"""

from .. import config

COMPONENTS = ("instruments", "seismoscopes", "citizens", "coherence")
DOWNGRADE = {"confirmed": "probable", "probable": "candidate"}


def instrument_score(n_stations: int, rms_s: float | None) -> int:
    """0 below 3 stations; else 25 + 3 per extra station (max 35), minus an RMS penalty, +5 if RMS < 0.2 s."""
    if n_stations < config.MIN_STATIONS_FOR_EVENT or rms_s is None:
        return 0
    score = min(35, 25 + 3 * (n_stations - config.MIN_STATIONS_FOR_EVENT))
    if rms_s > config.RMS_PENALTY_ABOVE_S:
        score -= (rms_s - config.RMS_PENALTY_ABOVE_S) * config.RMS_PENALTY_PER_S
    if rms_s < config.RMS_GOOD_S:
        score += 5
    return int(round(min(40, max(0, score))))


def scope_score(n_consistent: int, n_triggered_near: int) -> int:
    """20 x share of the seismoscopes that triggered within 25 km whose MMI is consistent."""
    if n_consistent <= 0:
        return 0
    return int(round(20 * min(1.0, n_consistent / max(1, n_triggered_near))))


def citizen_score(weights: list[float], n_consistent: int, n_considered: int) -> int:
    """min(1, sum of weights / 20) x share of consistent reports x 30."""
    if not n_considered:
        return 0
    volume = min(1.0, sum(weights) / config.CITIZEN_WEIGHT_SATURATION)
    return int(round(volume * (n_consistent / n_considered) * 30))


def coherence_score(residuals: list[float]) -> int:
    """10 when every report sits on the attenuation curve, 0 when the mean miss reaches the outlier level."""
    if not residuals:
        return 0
    mean_abs = sum(abs(r) for r in residuals) / len(residuals)
    return int(round(10 * max(0.0, 1 - mean_abs / config.RESIDUAL_OUTLIER)))


def total(breakdown: dict) -> int:
    """Sum of the four components."""
    return int(sum(breakdown.get(k, 0) for k in COMPONENTS))


def decide_state(score: int, instruments: int, crowd_only: bool, n_reports: int,
                 populated: bool, age_s: float, high_issue: bool) -> str:
    """Event state from the score; a high-severity evidence issue lowers it one level."""
    if crowd_only:
        return "unverified_crowd"
    if instruments > 0 and n_reports == 0 and populated and age_s >= config.INSTRUMENT_ONLY_AFTER_S:
        return "instrument_only"
    if score >= config.CONFIRMED_MIN and instruments >= config.CONFIRMED_MIN_INSTRUMENT_SCORE:
        state = "confirmed"
    elif score >= config.PROBABLE_MIN:
        state = "probable"
    else:
        state = "candidate"
    return DOWNGRADE.get(state, state) if high_issue else state


def alert_status(state: str, population_exposed: bool, current: str) -> str:
    """pending_approval for a confirmed event that exposes people. Approval is never undone here."""
    if current == "approved":
        return "approved"
    return "pending_approval" if state == "confirmed" and population_exposed else "none"
