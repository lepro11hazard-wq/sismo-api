"""WebSocket hub for /ws/live.

Any code (async routes, sync routes running in a thread pool, the demo runner)
calls publish(type, data). Messages go through one queue and are sent in order
to every connected dashboard as {"type", "data", "ms"}.

Message types: event_upsert, report, station_status, pick, scope, story_step,
analyst_notification, and reset (the database was cleared).
"""

import asyncio
import json
import logging

from fastapi import WebSocket

from .util import now_ms

log = logging.getLogger("sismo.realtime")


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queue: asyncio.Queue | None = None
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        """Call once from the app's event loop (lifespan)."""
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue()
        self._task = asyncio.create_task(self._pump())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    def publish(self, type_: str, data) -> None:
        """Queue a message for every client. Safe to call from any thread."""
        if self.loop is None or self.queue is None:
            return
        msg = {"type": type_, "data": data, "ms": now_ms()}
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            self.queue.put_nowait(msg)
        else:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, msg)

    async def _pump(self) -> None:
        while True:
            msg = await self.queue.get()
            text = json.dumps(msg, default=str)
            for ws in list(self.clients):
                try:
                    await ws.send_text(text)
                except Exception:  # noqa: BLE001 - a dead socket must not stop the others
                    self.disconnect(ws)


hub = Hub()
