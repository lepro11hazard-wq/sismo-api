"""Demo runner: Story mode and simulator scenarios, played inside the API process.

Story mode (PRD section 9) plays buea_tremor as six visible steps. Fusion is
paused while raw inputs arrive (steps 1-3) so the audience sees stations,
seismoscopes and reports first; step 4 fuses the picks (the event zone
appears), step 5 adds seismoscopes then reports (the score climbs), step 6
notifies the analyst. Each step waits ~8 s, or until "Step" is pressed.

A keep-alive sends heartbeats for the simulated network after a demo so the
stations do not all drop offline two minutes later.
"""

import asyncio
import contextlib
import logging
import math

import numpy as np
from sqlmodel import Session, select

from . import ingest
from .db import engine as db_engine, reset_db
from .fusion import engine
from .models import Event
from .realtime import hub
from .serialize import event_json
from .util import load_data, now_ms
from simulator.scenarios import SCENARIOS, Action, buea_tremor

log = logging.getLogger("sismo.demo")

STEP_PAUSE_S = 8
KEEPALIVE_S = 30
BUEA_CENTRE = (4.167, 9.233)
TITLES = [
    "Station detects vibration",
    "Seismoscope records displacement",
    "Residents report",
    "Fusion correlates",
    "Confidence changes",
    "Analyst notified",
]


def where_from_buea(lat: float, lon: float) -> str:
    """Plain place description, e.g. '4.6 km ENE of Buea'."""
    dy = (lat - BUEA_CENTRE[0]) * 111.32
    dx = (lon - BUEA_CENTRE[1]) * 111.32 * math.cos(math.radians(lat))
    km = math.hypot(dx, dy)
    if km < 1:
        return "in Buea"
    points = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    bearing = (math.degrees(math.atan2(dx, dy)) + 360) % 360
    return f"{km:.1f} km {points[int((bearing + 11.25) // 22.5) % 16]} of Buea"


def latest_event() -> Event | None:
    with Session(db_engine) as s:
        return s.exec(select(Event).order_by(Event.updated_ms.desc())).first()


class DemoRunner:
    def __init__(self) -> None:
        self.task: asyncio.Task | None = None
        self.keepalive: asyncio.Task | None = None
        self.advance = asyncio.Event()
        self.mode: str | None = None  # "story" or a scenario name
        self.manual = False
        self.step = 0

    # --- public controls ---------------------------------------------------------------

    def state(self) -> dict:
        running = self.task is not None and not self.task.done()
        return {"running": running, "mode": self.mode, "step": self.step, "total": len(TITLES),
                "manual": self.manual, "titles": TITLES, "pause_s": STEP_PAUSE_S}

    async def reset(self) -> None:
        await self.stop()
        await asyncio.to_thread(reset_db)
        self.mode, self.step = None, 0
        hub.publish("reset", {})

    async def play(self, manual: bool = False) -> None:
        await self.reset()
        self.mode, self.manual = "story", manual
        self.task = asyncio.create_task(self._story())

    async def step_forward(self) -> None:
        """Skip the current pause; if no story is running, start one in manual mode."""
        if self.mode == "story" and self.task and not self.task.done():
            self.manual = True
            self.advance.set()
        else:
            await self.play(manual=True)

    async def scenario(self, name: str) -> float:
        await self.reset()
        self.mode = name
        actions = SCENARIOS[name](now_ms(), np.random.default_rng(42))
        self.task = asyncio.create_task(self._scenario(actions))
        return actions[-1].t_s

    # --- internals -----------------------------------------------------------------------

    async def stop(self) -> None:
        for t in (self.task, self.keepalive):
            if t and not t.done():
                t.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await t
        self.task = self.keepalive = None
        engine.GATE.paused = engine.GATE.hold_notifications = False

    def _start_keepalive(self, codes: list[str]) -> None:
        async def beat() -> None:
            while True:
                await asyncio.sleep(KEEPALIVE_S)
                for code in codes:
                    await asyncio.to_thread(ingest.dispatch, "/api/seismic/heartbeat",
                                            {"station_code": code, "ts_ms": now_ms()})
        if self.keepalive is None or self.keepalive.done():
            self.keepalive = asyncio.create_task(beat())

    async def _post(self, a: Action) -> None:
        try:
            await asyncio.to_thread(ingest.dispatch, a.path, a.payload)
        except Exception:  # noqa: BLE001 - one bad action must not stop the demo
            log.exception("demo action failed: %s", a.label)

    async def _scenario(self, actions: list[Action]) -> None:
        t0 = asyncio.get_running_loop().time()
        start = now_ms()
        for a in actions:
            wait = a.t_s - (asyncio.get_running_loop().time() - t0)
            if wait > 0:
                await asyncio.sleep(wait)
            await self._post(a)
        alive = {a.payload["station_code"] for a in actions
                 if a.path.endswith("heartbeat") and a.payload["ts_ms"] >= start}
        self._start_keepalive(sorted(alive))

    # --- Story mode ------------------------------------------------------------------------

    def _announce(self, step: int, text: str, highlight: dict) -> None:
        self.step = step
        hub.publish("story_step", {
            "step": step, "total": len(TITLES), "title": TITLES[step - 1], "text": text, "highlight": highlight,
            "mode": "manual" if self.manual else "auto",
            "pause_s": None if self.manual or step == len(TITLES) else STEP_PAUSE_S,
        })

    async def _pause(self) -> None:
        if self.manual:
            await self.advance.wait()
        else:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.advance.wait(), STEP_PAUSE_S)

    async def _story(self) -> None:
        engine.GATE.paused = engine.GATE.hold_notifications = True
        try:
            actions = buea_tremor(now_ms(), np.random.default_rng(42))
            steps = [self._s1, self._s2, self._s3, self._s4, self._s5, self._s6]
            for i, fn in enumerate(steps, start=1):
                self.advance.clear()
                await fn(i, actions)
                if i < len(steps):
                    await self._pause()
        finally:
            engine.GATE.paused = engine.GATE.hold_notifications = False

    async def _s1(self, step: int, actions: list[Action]) -> None:
        codes = [s["code"] for s in load_data("stations.json")["stations"]]
        for code in codes:
            await asyncio.to_thread(ingest.dispatch, "/api/seismic/heartbeat", {"station_code": code, "ts_ms": now_ms()})
        self._start_keepalive(codes)
        picks = sorted((a for a in actions if a.path.endswith("picks")),
                       key=lambda a: (a.payload[0]["phase"], a.payload[0]["arrival_ms"]))
        first = picks[0].payload[0]
        self._announce(step, f"{first['station_code']} records the first P wave. The other stations follow within seconds.",
                       {"type": "station", "code": first["station_code"], "arrival_ms": first["arrival_ms"]})
        prev = first["arrival_ms"]
        for a in picks:
            p = a.payload[0]
            await asyncio.sleep(min(1.2, max(0.15, (p["arrival_ms"] - prev) / 1000 * 0.6)) if p["phase"] == "P" else 0.15)
            prev = p["arrival_ms"]
            await self._post(a)

    async def _s2(self, step: int, actions: list[Action]) -> None:
        scopes = sorted((a for a in actions if a.path == "/api/seismoscope"), key=lambda a: a.payload["scope_id"] != "SC-01")
        lead = scopes[0].payload
        names = {s["scope_id"]: s["name"] for s in load_data("seismoscopes.json")["seismoscopes"]}
        self._announce(step, f"{lead['scope_id']} {names[lead['scope_id']]} records {lead['peak_displacement_mm']} mm "
                             f"of peak displacement, heading {lead['direction_deg']:.0f}°.",
                       {"type": "scope", "scope_id": lead["scope_id"], "name": names[lead["scope_id"]],
                        "lat": lead["lat"], "lon": lead["lon"], "peak_displacement_mm": lead["peak_displacement_mm"],
                        "direction_deg": lead["direction_deg"]})
        for a in scopes:
            await self._post(a)
            await asyncio.sleep(0.8)

    async def _s3(self, step: int, actions: list[Action]) -> None:
        reports = [a for a in actions if a.path == "/api/reports"]
        n_sources = {a.payload["source"] for a in reports}
        self._announce(step, f"{len(reports)} reports arrive by {', '.join(sorted(n_sources)).upper()}, "
                             "including a prank from Limbe and phones that were offline.",
                       {"type": "reports"})
        gap = min(0.25, 6.0 / max(1, len(reports)))
        for a in reports:
            await self._post(a)
            await asyncio.sleep(gap)

    async def _s4(self, step: int, actions: list[Action]) -> None:
        await asyncio.to_thread(ingest.run_engine, ("picks",))
        ev = latest_event()
        stations = (ev.breakdown or {}).get("details", {}).get("stations", []) if ev else []
        self._announce(step, f"{len(stations)} stations agree on a location by grid search. "
                             f"The event zone (±{ev.uncertainty_km:.1f} km) appears." if ev else "No event could be formed.",
                       {"type": "event", "event_id": ev.id if ev else None, "stations": stations})

    async def _s5(self, step: int, actions: list[Action]) -> None:
        ev = latest_event()
        self._announce(step, "Seismoscopes, then citizen reports, are checked against the predicted intensity.",
                       {"type": "event", "event_id": ev.id if ev else None})
        await asyncio.to_thread(ingest.run_engine, ("picks", "scopes"))
        await asyncio.sleep(2.5)
        await asyncio.to_thread(ingest.run_engine, engine.ALL_SOURCES)

    async def _s6(self, step: int, actions: list[Action]) -> None:
        ev = latest_event()
        if ev is None:
            self._announce(step, "No event to report.", {"type": "none"})
            return
        where = where_from_buea(ev.lat, ev.lon)
        title = {"confirmed": "Confirmed event", "probable": "Probable event"}.get(ev.state, "Event")
        self._announce(step, f"{title} · {ev.confidence} · {where}. A human must review and approve the alert.",
                       {"type": "event", "event_id": ev.id})
        hub.publish("analyst_notification", {
            "event_id": ev.id, "title": title, "state": ev.state, "confidence": ev.confidence, "where": where,
            "alert_status": ev.alert_status, "text": f"{title} · {ev.confidence} · {where} · Review",
            "event": event_json(ev),
        })


runner = DemoRunner()
