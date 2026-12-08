"""Surface stores: where a surface's record (Slack message ids, components, data model, UI state)
lives between an agent message and a later click.

Two implementations of the :class:`a2ui_blockkit.protocols.SurfaceStore` protocol:

* :class:`JsonFileStore` — one JSON file, written atomically (``0600``), records idle for 14 days
  dropped. Good for one process; several processes need a shared store.
* :class:`MemoryStore` — a dict; for tests and short-lived processes.

Write your own (Redis, SQL...) by implementing ``get`` / ``put`` / ``delete`` / ``items``; the
lookups below are derived from ``items``.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Optional

STATE_TTL_SECONDS = 14 * 24 * 3600


class _Lookups:
    """Lookups shared by the stores, derived from ``items()``."""

    def items(self) -> Iterable[tuple[str, dict]]:  # pragma: no cover - overridden
        raise NotImplementedError

    def find_rpc(self, session_key: str, call_id: str) -> Optional[tuple[str, dict]]:
        """The surface of *session_key* waiting for the agent's answer to *call_id*."""
        for key, rec in self.items():
            if rec.get("session_key") == session_key and call_id in (rec.get("rpc") or {}):
                return key, rec
        return None

    def find_by_message(self, channel: str, ts: str) -> Optional[tuple[str, dict]]:
        """The surface posted as Slack message *ts* in *channel*."""
        for key, rec in self.items():
            if ts and rec.get("ts") == ts and rec.get("channel") == channel:
                return key, rec
        return None

    def find_home(self, user_id: str) -> Optional[tuple[str, dict]]:
        """The App Home surface published for *user_id*."""
        for key, rec in self.items():
            if rec.get("surface") == "home" and rec.get("home_user") == user_id:
                return key, rec
        return None


class JsonFileStore(_Lookups):
    """``{key: record}`` in one JSON file, written atomically; records older than 14 days drop."""

    def __init__(self, path: "str | Path", ttl_seconds: float = STATE_TTL_SECONDS):
        self.path = Path(path)
        self.ttl = ttl_seconds
        self._lock = threading.RLock()

    def _load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw.get("surfaces", {}) if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, surfaces: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()
        surfaces = {k: v for k, v in surfaces.items() if now - float(v.get("updated_at") or now) < self.ttl}
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent, delete=False) as fh:
            json.dump({"surfaces": surfaces}, fh, ensure_ascii=False)
            tmp = fh.name
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def get(self, key: str) -> Optional[dict]:
        with self._lock:
            return self._load().get(key)

    def put(self, key: str, record: dict) -> None:
        with self._lock:
            surfaces = self._load()
            record["updated_at"] = time.time()
            surfaces[key] = record
            self._save(surfaces)

    def delete(self, key: str) -> None:
        with self._lock:
            surfaces = self._load()
            if surfaces.pop(key, None) is not None:
                self._save(surfaces)

    def items(self) -> list[tuple[str, dict]]:
        with self._lock:
            return list(self._load().items())


class MemoryStore(_Lookups):
    """``{key: record}`` in memory (records are deep-copied in and out, like the file store)."""

    def __init__(self) -> None:
        self._data: dict[str, str] = {}
        self._lock = threading.RLock()

    def get(self, key: str) -> Optional[dict]:
        with self._lock:
            raw = self._data.get(key)
        return json.loads(raw) if raw is not None else None

    def put(self, key: str, record: dict) -> None:
        record["updated_at"] = time.time()
        with self._lock:
            self._data[key] = json.dumps(record, ensure_ascii=False)

    def delete(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)

    def items(self) -> list[tuple[str, dict]]:
        with self._lock:
            snapshot = list(self._data.items())
        return [(k, json.loads(v)) for k, v in snapshot]
