"""Play a SIMULATED scenario against the Sismo API.

Usage (from sismo-api, venv active):
    python simulator/simulate.py buea_tremor --speed 1
    python simulator/simulate.py buea_tremor --speed 10 --reset
Options: --api http://localhost:8000 (or env SISMO_API_BASE), --seed 42
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `backend` imports work

import numpy as np  # noqa: E402

from backend.app.util import now_ms  # noqa: E402
from simulator.scenarios import SCENARIOS  # noqa: E402


def post(api: str, path: str, payload) -> tuple[int, str]:
    """POST JSON with only the standard library. Returns (status, body)."""
    req = urllib.request.Request(
        api + path, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


def run(name: str, api: str, speed: float, seed: int, reset: bool) -> int:
    if reset:
        print("reset:", post(api, "/api/demo/reset", {})[0])
    start_ms = now_ms()
    actions = SCENARIOS[name](start_ms, np.random.default_rng(seed))
    print(f"SIMULATED scenario '{name}': {len(actions)} posts over ~{actions[-1].t_s:.0f} s at speed {speed}")
    t0, ok, failed = time.monotonic(), Counter(), 0
    for a in actions:
        wait = a.t_s / speed - (time.monotonic() - t0)
        if wait > 0:
            time.sleep(wait)
        status, body = post(api, a.path, a.payload)
        if status == 200:
            ok[a.label.split(" ")[0]] += 1
            if a.label != "heartbeat":
                print(f"[{a.t_s:5.1f}s] {a.label}")
        else:
            failed += 1
            print(f"[{a.t_s:5.1f}s] FAILED {status} {a.path}: {body[:200]}")
    lag = (time.monotonic() - t0) - actions[-1].t_s / speed
    print(f"done in {time.monotonic() - t0:.1f} s:", dict(ok), "failed:", failed)
    if lag > 2:
        print(f"WARNING: finished {lag:.0f} s behind schedule; timestamps vs received_ms will look skewed.")
    print_events(api)
    return 1 if failed else 0


def print_events(api: str) -> None:
    """One line per event after the run: state, score and where."""
    with urllib.request.urlopen(api + "/api/events", timeout=10) as resp:
        events = json.loads(resp.read())
    if not events:
        print("events: none")
    for e in events:
        print(f"event #{e['id']}: {e['state']} {e['confidence']}/100 at {e['lat']:.3f} N {e['lon']:.3f} E "
              f"(±{e['uncertainty_km']} km), alert={e['alert_status']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sismo SIMULATED scenario player")
    parser.add_argument("scenario", choices=sorted(SCENARIOS))
    parser.add_argument("--speed", type=float, default=1.0)
    # 127.0.0.1, not localhost: on Windows "localhost" tries IPv6 first and costs ~2 s per request.
    parser.add_argument("--api", default=os.getenv("SISMO_API_BASE", "http://127.0.0.1:8000"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reset", action="store_true", help="clear the DB first")
    args = parser.parse_args()
    try:
        sys.exit(run(args.scenario, args.api.rstrip("/"), args.speed, args.seed, args.reset))
    except urllib.error.URLError as exc:
        sys.exit(f"Cannot reach the API at {args.api}: {exc.reason}. Is uvicorn running?")


if __name__ == "__main__":
    main()
