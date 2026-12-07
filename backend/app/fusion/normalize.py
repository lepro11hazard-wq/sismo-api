"""Step 1 - Normalize: turn every input into the same units before fusing.

Citizens describe shaking in words, seismoscopes in millimetres, phones in g.
This step converts all of them to one scale, the Modified Mercalli Intensity
(MMI, 1-12), and gives every report a WGS84 position (from GPS, or from the
centre of the quarter the person named). All times are already UTC ms.
"""

import re

from .. import config
from ..util import load_data

SIGN_WORDS = {"ASH": "ash", "GAS": "gas", "ROCK": "rockfall", "GLOW": "glow"}

# Plain questions from the report form, strongest first, with the MMI a "yes" means.
QUESTION_MMI = [
    ("damage", 7),
    ("hard_to_stand", 6),
    ("woke_or_objects_fell", 5),
    ("hanging_objects_swung", 4),
]


def answers_to_mmi(answers: dict | None) -> int | None:
    """The strongest question answered "yes" sets the MMI; "felt it" alone is III, not felt is I."""
    if not answers:
        return None
    for key, mmi in QUESTION_MMI:
        if answers.get(key):
            return mmi
    if "felt" in answers:
        return config.FELT_ONLY_MMI if answers["felt"] else config.NOT_FELT_MMI
    return None


def sms_level_to_mmi(level: int) -> int | None:
    """SMS level 1-5 maps to MMI II-VI."""
    return config.SMS_LEVEL_TO_MMI.get(level)


def _lookup(value: float, table: list[tuple[float, int]]) -> int:
    """Highest MMI whose threshold the value reaches; below every threshold means MMI I."""
    mmi = 1
    for threshold, level in table:
        if value >= threshold:
            mmi = level
    return mmi


def displacement_to_mmi(mm: float) -> int:
    """Seismoscope peak displacement (mm) to an approximate MMI using the config table."""
    return _lookup(mm, config.SCOPE_DISPLACEMENT_TO_MMI)


def pga_to_mmi(peak_g: float) -> int:
    """Phone-sensor peak acceleration (g) to an approximate MMI using the config table."""
    return _lookup(peak_g, config.PHONE_PGA_TO_MMI)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _gazetteer() -> dict[str, dict]:
    return {_key(q["name"]): q for q in load_data("quarters.json")["quarters"]}


def find_quarter(name: str | None) -> dict | None:
    """Gazetteer entry for a quarter name, ignoring case, spaces and punctuation."""
    return _gazetteer().get(_key(name)) if name else None


def quarter_location(name: str | None) -> tuple[float, float] | None:
    """(lat, lon) of a quarter's centre, or None if unknown."""
    q = find_quarter(name)
    return (q["lat"], q["lon"]) if q else None


def parse_sms(text: str | None) -> dict | None:
    """Read 'Q <1-5> <QUARTER> [RUMBLE] [ASH|GAS|ROCK|GLOW]'. Returns None if it does not fit."""
    tokens = (text or "").upper().split()
    if len(tokens) < 3 or tokens[0] != "Q" or not tokens[1].isdigit():
        return None
    level, rest = int(tokens[1]), tokens[2:]
    sounds = "RUMBLE" in rest
    signs = [SIGN_WORDS[t] for t in rest if t in SIGN_WORDS]
    words = [t for t in rest if t != "RUMBLE" and t not in SIGN_WORDS]
    q = find_quarter(" ".join(words))
    return {
        "level": level,
        "quarter": q["name"] if q else " ".join(words).title(),
        "sounds": sounds,
        "visible_signs": signs,
    }


def _mmi_for(r: dict) -> int | None:
    """Pick the MMI source that fits the report's channel."""
    if r.get("source") == "phone_sensor" and (r.get("answers") or {}).get("peak_g") is not None:
        return pga_to_mmi(r["answers"]["peak_g"])
    return answers_to_mmi(r.get("answers"))


def normalize_report(r: dict) -> dict:
    """Fill a report's MMI and position if missing. Returns a new dict; never overwrites given values."""
    out = dict(r)
    if out.get("source") in ("sms", "ussd") and out.get("raw_text"):
        parsed = parse_sms(out["raw_text"])
        if parsed:
            out["mmi"] = out.get("mmi") or sms_level_to_mmi(parsed["level"])
            out["quarter"] = out.get("quarter") or parsed["quarter"]
            out["sounds"] = bool(out.get("sounds")) or parsed["sounds"]
            out["visible_signs"] = sorted(set(out.get("visible_signs") or []) | set(parsed["visible_signs"]))
    if out.get("mmi") is None:
        out["mmi"] = _mmi_for(out)
    if out.get("lat") is None or out.get("lon") is None:
        loc = quarter_location(out.get("quarter"))
        if loc:
            out["lat"], out["lon"] = loc
    return out
