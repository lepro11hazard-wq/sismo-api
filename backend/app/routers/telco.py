"""Africa's Talking USSD callback. (Inbound SMS comes next.)

Africa's Talking POSTs form-encoded sessionId, phoneNumber and text, where text
holds every answer so far joined by '*' (e.g. "1*2*3"). We reply with plain text
starting "CON " (show the next menu) or "END " (close the session).

A finished USSD report is saved through the SAME pipeline as web reports
(ingest.store_report: rate limit, duplicates, trust), with source=ussd and only
the SHA-256 hash of the phone number.
"""

from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from sqlmodel import Session

from .. import config, ingest
from ..db import get_session
from ..schemas import ReportIn

router = APIRouter(prefix="/api", tags=["telco"])

STRENGTHS = ["Light", "Strong", "Very strong"]
QUARTERS = ["Buea Town", "Molyko", "Great Soppo", "Bokwango", "Muea", "Limbe", "Tiko", "Other"]
# Buea Town is not in quarters.json, so the menu carries its approximate centre. Approximate, verify.
EXTRA_POSITIONS = {"Buea Town": (4.153, 9.241)}

MAIN_MENU = "CON Sismo - Mount Cameroon\n1. Report a tremor"
STRENGTH_MENU = "CON How strong was it?\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(STRENGTHS, 1))
QUARTER_MENU = "CON Where are you?\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(QUARTERS, 1))
THANKS = "END Thank you. Stay safe."
INVALID = "END Sorry, that choice is not valid. Please dial again."


def _choice(answer: str, options: list[str]) -> int | None:
    """1-based menu number typed by the user, or None if it is not one of the options."""
    return int(answer) if answer.isdigit() and 1 <= int(answer) <= len(options) else None


def ussd_step(text: str) -> tuple[str, dict | None]:
    """Read the answers so far and return (reply, report fields once the menu is complete).

    Empty text = first screen. "1" = asked for strength. "1*2" = asked for quarter.
    "1*2*3" = done: Strong tremor in Great Soppo.
    """
    answers = [a.strip() for a in text.split("*")] if text.strip() else []
    if not answers:
        return MAIN_MENU, None
    if answers[0] != "1":
        return INVALID, None
    if len(answers) == 1:
        return STRENGTH_MENU, None
    strength = _choice(answers[1], STRENGTHS)
    if strength is None:
        return INVALID, None
    if len(answers) == 2:
        return QUARTER_MENU, None
    q = _choice(answers[2], QUARTERS)
    if q is None or len(answers) > 3:
        return INVALID, None
    quarter = QUARTERS[q - 1]
    fields = {"mmi": config.STRENGTH_TO_MMI[strength], "answers": {"strength": STRENGTHS[strength - 1]},
              "quarter": None if quarter == "Other" else quarter}
    if quarter in EXTRA_POSITIONS:
        fields["lat"], fields["lon"] = EXTRA_POSITIONS[quarter]
    return THANKS, fields


def handle_ussd(session: Session, form: dict[str, str]) -> str:
    """Answer one USSD request; on the last screen save the report (hashed phone, source=ussd)."""
    reply, fields = ussd_step(form.get("text", ""))
    if fields is not None:
        ingest.store_report(session, ReportIn(source="ussd", phone=form.get("phoneNumber") or None, **fields))
    return reply


async def read_form(request: Request) -> dict[str, str]:
    """Parse a form-encoded body with the standard library (no python-multipart needed)."""
    body = (await request.body()).decode("utf-8", errors="replace")
    return {k: v[0] for k, v in parse_qs(body, keep_blank_values=True).items()}


@router.post("/ussd", response_class=PlainTextResponse)
async def ussd(request: Request, session: Session = Depends(get_session)) -> str:
    """Africa's Talking USSD callback: 1) Report a tremor -> strength -> quarter -> thank you."""
    form = await read_form(request)
    return await run_in_threadpool(handle_ussd, session, form)
