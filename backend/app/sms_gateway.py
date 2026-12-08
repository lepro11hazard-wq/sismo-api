"""Send an approved alert by SMS through the Africa's Talking SANDBOX only.

Called only from POST /api/events/{id}/approve, after a person has approved the alert.
The URL is the sandbox one and AT_USERNAME must be "sandbox", so this code cannot reach
real phones. If the key or the test numbers are missing, nothing is sent and the reason
is logged and returned. Test numbers are never written to the database or the logs.
Uses the standard library (urllib), no extra package.
"""

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from . import config

log = logging.getLogger("sismo.sms")

SANDBOX_URL = "https://api.sandbox.africastalking.com/version1/messaging"


def alert_text(event) -> str:
    """The SMS body: what, where, when (UTC), how sure, what to do."""
    when = datetime.fromtimestamp(event.origin_ms / 1000, tz=timezone.utc).strftime("%H:%M")
    sim = "SIMULATED " if event.simulated else ""
    return (f"SISMO {sim}TEST ALERT (sandbox): earth tremor near {event.lat:.2f}N {event.lon:.2f}E "
            f"at {when} UTC, confidence {event.confidence}/100. Approved by an analyst. "
            "Stay calm, keep away from damaged buildings and slopes.")


def why_not_ready() -> str | None:
    """Reason the sandbox cannot be used, or None if it is ready."""
    if config.AT_USERNAME != "sandbox":
        return "AT_USERNAME is not 'sandbox' (only the sandbox is allowed)"
    if not config.AT_API_KEY:
        return "AT_API_KEY not set"
    if not config.AT_TEST_NUMBERS:
        return "AT_TEST_NUMBERS not set"
    return None


def _post(text: str, numbers: list[str]) -> dict:
    """One HTTP call to the sandbox messaging API. Returns its JSON reply."""
    body = urllib.parse.urlencode({"username": "sandbox", "to": ",".join(numbers), "message": text}).encode()
    req = urllib.request.Request(SANDBOX_URL, data=body, method="POST", headers={
        "apiKey": config.AT_API_KEY, "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode() or "{}")


def send_alert(event) -> str:
    """Send the alert to the test numbers. Returns a one-line summary for the dashboard."""
    reason = why_not_ready()
    if reason:
        log.warning("Alert SMS for event %s not sent: %s", event.id, reason)
        return f"SANDBOX · not sent: {reason}"
    numbers = config.AT_TEST_NUMBERS
    try:
        reply = _post(alert_text(event), numbers)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        log.error("Alert SMS for event %s failed: %s", event.id, exc)
        return f"SANDBOX · sending failed: {exc}"
    recipients = (reply.get("SMSMessageData") or {}).get("Recipients") or []
    ok = sum(1 for r in recipients if str(r.get("status", "")).lower() == "success")
    log.info("Alert SMS for event %s: %d of %d test numbers accepted by the sandbox", event.id, ok, len(numbers))
    return f"SANDBOX · sent to {ok} of {len(numbers)} test numbers"
