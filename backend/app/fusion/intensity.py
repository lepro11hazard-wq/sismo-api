"""Step 4 - Felt-intensity check: does what people felt fit where the event is?

Shaking gets weaker with distance from the hypocenter. A simple attenuation
formula (placeholder coefficients in config) predicts the MMI at any place.
Each report or seismoscope is compared with that prediction: the residual is
observed minus predicted. Small residuals (<= 1.5) are consistent; big ones
(> 2.5) are outliers, for example a prank from a town far away.
"""

import math

from .. import config
from ..util import load_data
from .locate import distance_km


def predicted_mmi(hypo_km: float, magnitude: float) -> float:
    """MMI expected at a hypocentral distance: A + B*M - C*log10(R), clamped to 1-12."""
    mmi = config.ATTEN_A + config.ATTEN_B * magnitude - config.ATTEN_C * math.log10(max(hypo_km, 1.0))
    return min(12.0, max(1.0, mmi))


def hypocentral_km(lat: float, lon: float, event: dict) -> float:
    """Straight-line distance from a point on the surface to the hypocenter (depth included)."""
    return math.hypot(distance_km(lat, lon, event["lat"], event["lon"]), event.get("depth_km") or 0.0)


def residual(observed: float, predicted: float) -> float:
    """Observed minus predicted MMI. Positive means people felt more than expected."""
    return round(observed - predicted, 2)


def classify(res: float) -> str:
    """consistent (|res| <= 1.5), outlier (|res| > 2.5), otherwise partly_consistent."""
    if abs(res) <= config.RESIDUAL_CONSISTENT:
        return "consistent"
    if abs(res) > config.RESIDUAL_OUTLIER:
        return "outlier"
    return "partly_consistent"


def consistency_factor(label: str) -> float:
    """How much a report counts given its fit: 1, 0.5 or 0."""
    return {"consistent": 1.0, "partly_consistent": config.PARTLY_CONSISTENT_FACTOR}.get(label, 0.0)


def exposed_quarters(event: dict) -> list[dict]:
    """Quarters where the predicted MMI reaches the alert level, strongest first."""
    if event.get("magnitude_est") is None:
        return []
    out = []
    for q in load_data("quarters.json")["quarters"]:
        mmi = predicted_mmi(hypocentral_km(q["lat"], q["lon"], event), event["magnitude_est"])
        if mmi >= config.ALERT_MIN_MMI:
            out.append({
                "name": q["name"],
                "predicted_mmi": round(mmi, 1),
                "distance_km": round(distance_km(q["lat"], q["lon"], event["lat"], event["lon"]), 1),
            })
    return sorted(out, key=lambda q: -q["predicted_mmi"])
