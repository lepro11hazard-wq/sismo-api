"""Small helpers shared by routers: time, phone hashing, reference data."""

import hashlib
import json
import time
from datetime import datetime, timezone
from functools import lru_cache

from .config import DATA_DIR


def now_ms() -> int:
    """Current UTC time in milliseconds."""
    return int(time.time() * 1000)


def iso_to_ms(value: str) -> int:
    """Convert an ISO-8601 string to UTC ms. A string with no zone is treated as UTC."""
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def hash_phone(phone: str | None) -> str | None:
    """SHA-256 of a phone number with spaces removed. Raw numbers are never stored."""
    if not phone:
        return None
    normalized = "".join(phone.split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


@lru_cache
def load_data(name: str) -> dict:
    """Load a reference JSON file from backend/app/data/."""
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
