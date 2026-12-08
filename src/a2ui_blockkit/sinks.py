"""Ready-made agent sinks.

:class:`QueueSink` keeps renderer -> agent events in memory until the agent pulls them. It is
what pull-based hosts (an MCP server, a job runner, a test) use when there is no way to push a
new turn into the agent: the agent calls a tool such as ``a2ui_events`` to collect clicks.
"""
from __future__ import annotations

import asyncio
import threading
import time
from collections import deque
from dataclasses import asdict
from typing import Any, Optional


class QueueSink:
    """Thread-safe FIFO of :class:`a2ui_blockkit.core.AgentEvent`. ``maxlen`` drops the oldest."""

    undelivered_hint = "(the agent's event queue is full or closed)"

    def __init__(self, maxlen: int = 500):
        self._q: deque = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self.closed = False

    def deliver(self, event: Any) -> bool:
        if self.closed:
            return False
        with self._lock:
            self._q.append((time.time(), event))
        return True

    def __len__(self) -> int:
        with self._lock:
            return len(self._q)

    def drain(self, max_events: int = 50, *, session_key: Optional[str] = None,
              surface_id: Optional[str] = None) -> list[dict]:
        """Remove and return up to *max_events* matching events as plain dicts (oldest first)."""
        out: list[dict] = []
        with self._lock:
            keep: deque = deque(maxlen=self._q.maxlen)
            while self._q:
                at, ev = self._q.popleft()
                match = ((session_key is None or ev.session_key == session_key)
                         and (surface_id is None or ev.surface_id == surface_id))
                if match and len(out) < max_events:
                    item = asdict(ev) if hasattr(ev, "__dataclass_fields__") else dict(ev)
                    item["received_at"] = at
                    out.append(item)
                else:
                    keep.append((at, ev))
            self._q = keep
        return out

    async def poll(self, wait_seconds: float = 0.0, max_events: int = 50, *, session_key: Optional[str] = None,
                   surface_id: Optional[str] = None, interval: float = 0.25) -> list[dict]:
        """:meth:`drain`, waiting up to *wait_seconds* for at least one matching event."""
        deadline = time.monotonic() + max(0.0, wait_seconds)
        while True:
            got = self.drain(max_events, session_key=session_key, surface_id=surface_id)
            if got or time.monotonic() >= deadline:
                return got
            await asyncio.sleep(interval)
