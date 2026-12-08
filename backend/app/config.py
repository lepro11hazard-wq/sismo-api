"""Settings and fusion constants for Sismo, all in ONE place.

Environment settings come from real environment variables (Render) or from a
local `.env` file (development). Every fusion constant below is a placeholder
that must be checked by a geophysicist before any real-world use.
"""

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]  # sismo-api/
DATA_DIR = Path(__file__).resolve().parent / "data"


def _load_dotenv(path: Path) -> None:
    """Read KEY=VALUE lines from .env into os.environ (real env vars win)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(ROOT_DIR / ".env")

# --- Environment settings ---------------------------------------------------
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(ROOT_DIR / 'sismo.db').as_posix()}")
# Comma-separated list of allowed frontend origins for CORS.
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:8080,http://127.0.0.1:8080")
ANALYST_TOKEN = os.getenv("ANALYST_TOKEN", "")
AT_USERNAME = os.getenv("AT_USERNAME", "sandbox")
AT_API_KEY = os.getenv("AT_API_KEY", "")
# Comma-separated test numbers that receive the approved alert from the sandbox (e.g. +237670000001).
AT_TEST_NUMBERS = [n.strip() for n in os.getenv("AT_TEST_NUMBERS", "").split(",") if n.strip()]

# --- Station health ---------------------------------------------------------
STATION_OFFLINE_AFTER_S = 120  # ASSUMPTION - validate with geophysicist

# --- Velocity model ---------------------------------------------------------
P_VELOCITY_KMS = 6.0  # ASSUMPTION - validate with geophysicist
VP_VS_RATIO = 1.73  # ASSUMPTION - validate with geophysicist

# --- Association (PRD 8.2) --------------------------------------------------
MIN_STATIONS_FOR_EVENT = 3  # ASSUMPTION - validate with geophysicist
PICK_WINDOW_S = 10  # ASSUMPTION - validate with geophysicist
ATTACH_BEFORE_ORIGIN_S = 60  # ASSUMPTION - validate with geophysicist
ATTACH_AFTER_ORIGIN_S = 20 * 60  # ASSUMPTION - validate with geophysicist
ATTACH_RADIUS_KM = 40  # ASSUMPTION - validate with geophysicist
CROWD_MIN_REPORTS = 8  # ASSUMPTION - validate with geophysicist
CROWD_WINDOW_S = 5 * 60  # ASSUMPTION - validate with geophysicist
CROWD_RADIUS_KM = 5  # ASSUMPTION - validate with geophysicist

# --- Grid search (PRD 8.3) --------------------------------------------------
GRID_LAT = (4.00, 4.35)  # ASSUMPTION - validate with geophysicist
GRID_LON = (8.95, 9.45)  # ASSUMPTION - validate with geophysicist
GRID_STEP_DEG = 0.005  # ASSUMPTION - validate with geophysicist
GRID_DEPTH_KM = (0, 30)  # ASSUMPTION - validate with geophysicist
GRID_DEPTH_STEP_KM = 2  # ASSUMPTION - validate with geophysicist
UNCERTAINTY_RMS_MARGIN_S = 0.15  # ASSUMPTION - validate with geophysicist
# The margin is exactly 0.15 s with 6 stations (2 spare stations beyond the 4 unknowns
# lat/lon/depth/origin) and grows as sqrt(2 / spare) when stations drop out, so the zone
# widens when a station goes offline. ASSUMPTION - validate with geophysicist
ZONE_REFERENCE_SPARE_STATIONS = 2  # ASSUMPTION - validate with geophysicist
FALLBACK_UNCERTAINTY_KM = 8  # ASSUMPTION - validate with geophysicist

# --- Felt intensity (PRD 8.4) -----------------------------------------------
# Predicted MMI = A + B*M - C*log10(R_hypo_km). Placeholder coefficients.
ATTEN_A = 2.7  # ASSUMPTION - validate with geophysicist
ATTEN_B = 1.5  # ASSUMPTION - validate with geophysicist
ATTEN_C = 3.5  # ASSUMPTION - validate with geophysicist
RESIDUAL_CONSISTENT = 1.5  # ASSUMPTION - validate with geophysicist
RESIDUAL_OUTLIER = 2.5  # ASSUMPTION - validate with geophysicist
PARTLY_CONSISTENT_FACTOR = 0.5  # weight factor for 1.5 < residual <= 2.5. ASSUMPTION - validate with geophysicist
ALERT_MIN_MMI = 4  # a quarter is "exposed" at predicted MMI >= this. ASSUMPTION - validate with geophysicist

# --- Rough magnitude from amplitude (Richter-style, placeholder) -------------
# log10(A_mm) = M - MAG_LOG_DIST*log10(R) - MAG_LIN_DIST*R - MAG_CONST
MAG_LOG_DIST = 1.11  # ASSUMPTION - validate with geophysicist
MAG_LIN_DIST = 0.00189  # ASSUMPTION - validate with geophysicist
MAG_CONST = 2.09  # ASSUMPTION - validate with geophysicist

# --- Seismoscope displacement -> MMI lookup (PRD 8.1) -----------------------
# (minimum peak displacement in mm, MMI). Placeholder values.
SCOPE_DISPLACEMENT_TO_MMI = [  # ASSUMPTION - validate with geophysicist
    (0.05, 2),
    (0.2, 3),
    (0.5, 4),
    (1.5, 5),
    (4.0, 6),
    (10.0, 7),
]

# --- SMS level -> MMI (PRD 8.1) ---------------------------------------------
SMS_LEVEL_TO_MMI = {1: 2, 2: 3, 3: 4, 4: 5, 5: 6}  # ASSUMPTION - validate with geophysicist

# --- USSD strength 1 Light / 2 Strong / 3 Very strong -> MMI ----------------
# Light = felt (III), Strong = objects fell (V), Very strong = hard to stand (VI).
STRENGTH_TO_MMI = {1: 3, 2: 5, 3: 6}  # ASSUMPTION - validate with geophysicist

# --- Citizen answers -> MMI (PRD 8.1) ---------------------------------------
NOT_FELT_MMI = 1  # ASSUMPTION - validate with geophysicist
FELT_ONLY_MMI = 3  # "felt it" alone is II-III; we take III. ASSUMPTION - validate with geophysicist

# --- Phone sensor peak acceleration (g) -> MMI ------------------------------
PHONE_PGA_TO_MMI = [  # (minimum peak g, MMI). ASSUMPTION - validate with geophysicist
    (0.0017, 2),
    (0.014, 4),
    (0.039, 5),
    (0.092, 6),
    (0.18, 7),
    (0.34, 8),
]

# --- Filters (PRD 8.5) ------------------------------------------------------
RATE_LIMIT_REPORTS = 2  # ASSUMPTION - validate with geophysicist
RATE_LIMIT_WINDOW_S = 10 * 60  # ASSUMPTION - validate with geophysicist
DUPLICATE_WINDOW_S = 10 * 60  # ASSUMPTION - validate with geophysicist
TRUST_START = 0.5  # ASSUMPTION - validate with geophysicist
TRUST_CONFIRM_DELTA = 0.05  # ASSUMPTION - validate with geophysicist
TRUST_REJECT_DELTA = -0.15  # ASSUMPTION - validate with geophysicist
TRUST_MIN, TRUST_MAX = 0.05, 1.0  # ASSUMPTION - validate with geophysicist
VISIBLE_SIGNS_MIN_REPORTERS = 3  # ASSUMPTION - validate with geophysicist

# --- Confidence (PRD 8.6) ---------------------------------------------------
CONFIRMED_MIN = 80  # ASSUMPTION - validate with geophysicist
PROBABLE_MIN = 50  # ASSUMPTION - validate with geophysicist
CONFIRMED_MIN_INSTRUMENT_SCORE = 20  # ASSUMPTION - validate with geophysicist
SCOPE_RADIUS_KM = 25  # ASSUMPTION - validate with geophysicist
CITIZEN_WEIGHT_SATURATION = 20  # ASSUMPTION - validate with geophysicist
RMS_GOOD_S = 0.2  # ASSUMPTION - validate with geophysicist
RMS_PENALTY_ABOVE_S = 0.3  # ASSUMPTION - validate with geophysicist
RMS_PENALTY_PER_S = 50  # points lost per second of RMS above 0.3 s. ASSUMPTION - validate with geophysicist
INSTRUMENT_ONLY_AFTER_S = 5 * 60  # ASSUMPTION - validate with geophysicist
SCOPE_EXPECTED_MMI = 3  # a scope within 25 km should record predicted MMI >= III. ASSUMPTION - validate with geophysicist

# --- Explainability (PRD 8.8) -----------------------------------------------
POPULATED_QUARTER_RADIUS_KM = 10  # ASSUMPTION - validate with geophysicist
NO_REPORTS_AFTER_S = 5 * 60  # ASSUMPTION - validate with geophysicist
CROWD_CONFLICT_LEVELS = 2  # ASSUMPTION - validate with geophysicist
SCOPE_CONFLICT_LEVELS = 2  # ASSUMPTION - validate with geophysicist
HISTORY_MERGE_S = 10  # same-component score changes this close are merged into one entry

# --- Engine -----------------------------------------------------------------
EVENT_MATCH_S = 60  # a new location within this of an event's origin updates that event. ASSUMPTION - validate with geophysicist
