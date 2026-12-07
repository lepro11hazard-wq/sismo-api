"""Seismoscope records: one JSON record, or a CSV upload. Each input runs fusion and is broadcast live.

CSV columns: scope_id,lat,lon,peak_displacement_mm,direction_deg,recorded_iso
The CSV is sent as the raw request body (Content-Type: text/csv), so no extra
multipart library is needed.
"""

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session

from .. import ingest
from ..db import get_session
from ..schemas import ScopeIn
from ..util import iso_to_ms

router = APIRouter(prefix="/api/seismoscope", tags=["seismoscope"])

CSV_COLUMNS = ["scope_id", "lat", "lon", "peak_displacement_mm", "direction_deg", "recorded_iso"]


@router.post("")
def post_record(rec: ScopeIn, session: Session = Depends(get_session)) -> dict:
    """Store one seismoscope record."""
    rows = ingest.store_scopes(session, [rec.model_dump()])
    return {"stored": 1, "id": rows[0].id}


def parse_csv(text: str) -> list[dict]:
    """Turn CSV text into record dicts; raises ValueError with the bad line number."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    missing = set(CSV_COLUMNS) - set(reader.fieldnames or [])
    if missing:
        raise ValueError(f"missing columns: {', '.join(sorted(missing))}")
    out = []
    for line_no, r in enumerate(reader, start=2):
        try:
            out.append({
                "scope_id": r["scope_id"].strip(),
                "lat": float(r["lat"]),
                "lon": float(r["lon"]),
                "peak_displacement_mm": float(r["peak_displacement_mm"]),
                "direction_deg": float(r["direction_deg"]) if r["direction_deg"] else None,
                "recorded_ms": iso_to_ms(r["recorded_iso"]),
            })
        except (ValueError, KeyError) as exc:
            raise ValueError(f"line {line_no}: {exc}") from exc
    return out


@router.post("/upload")
async def upload_csv(request: Request, session: Session = Depends(get_session)) -> dict:
    """Store every row of a seismoscope CSV sent as the request body."""
    text = (await request.body()).decode("utf-8")
    try:
        records = parse_csv(text)
    except ValueError as exc:
        raise HTTPException(422, f"Bad CSV: {exc}") from exc
    rows = ingest.store_scopes(session, records)
    return {"stored": len(rows)}
