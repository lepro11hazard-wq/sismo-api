"""Demo controls. M1: reset only. Running scenarios from the API arrives with the dashboard."""

from fastapi import APIRouter

from ..db import reset_db

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.post("/reset")
def reset() -> dict:
    """Clear every table and reseed the reference stations."""
    reset_db()
    return {"reset": True}
