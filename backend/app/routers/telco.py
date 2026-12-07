"""Africa's Talking SMS inbound + USSD callback. Not built yet (milestone M4)."""

from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["telco"])
