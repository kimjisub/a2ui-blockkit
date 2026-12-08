"""Agent streaming for Plan / TaskCard surfaces: ``chat.startStream`` / ``appendStream`` /
``stopStream`` when the Slack client has them, else the ordinary (throttled) ``chat.update`` path.

Docs: https://docs.slack.dev/reference/methods/chat.startStream (``task_display_mode`` plan /
timeline, ``task_update`` and ``plan_update`` chunks, 10-minute stream lifetime, 50 tasks, 50
sources per task), https://docs.slack.dev/reference/methods/chat.appendStream,
https://docs.slack.dev/reference/methods/chat.stopStream.

A stream starts when a surface whose root is a Plan or TaskCard is first posted in a thread
(``@metadata.extensions.slack.stream: false`` opts out). Updates append the tasks that changed;
the stream stops once every task is ``complete`` / ``error``, when the surface is deleted, or
after :data:`STREAM_MAX_AGE` seconds (Slack closes streams at 10 minutes). After that the message is
an ordinary message and later updates use ``chat.update`` with the native plan block. Any stream
error turns streaming off for the surface and falls back to ``chat.postMessage`` /
``chat.update``.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any, Optional

from . import richtext

logger = logging.getLogger(__name__)

STREAM_MAX_AGE = 540.0
TERMINAL = frozenset({"complete", "error"})


def task_chunk(task: dict) -> dict:
    """A ``task_update`` chunk (details / output are strings in chunks)."""
    chunk: dict[str, Any] = {"type": "task_update", "id": task["task_id"], "title": task["title"],
                             "status": task["status"]}
    for key in ("details", "output"):
        if task.get(key):
            chunk[key] = richtext.plain_text(task[key])[:3000]
    if task.get("sources"):
        chunk["sources"] = task["sources"]
    if task.get("hide_title"):
        chunk["hide_title"] = True
    return chunk


def _sig(chunk: dict) -> str:
    return hashlib.sha1(json.dumps(chunk, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def eligible(slack: Any, rec: dict, rendered: Any) -> bool:
    state = (rec.get("stream") or {}).get("state")
    return bool(getattr(rendered, "stream", None)) and slack.start_stream is not None \
        and slack.append_stream is not None and slack.stop_stream is not None and bool(rec.get("thread_ts")) \
        and rec.get("surface") != "home" and not rec.get("safe") and not rec.get("frozen") \
        and state not in ("off", "done") and (state == "open" or not rec.get("ts"))


def _changes(stream: dict, st: dict) -> list[dict]:
    chunks: list[dict] = []
    if stream["mode"] == "plan" and stream.get("title") and stream["title"] != st.get("title"):
        chunks.append({"type": "plan_update", "title": stream["title"]})
        st["title"] = stream["title"]
    sigs = st.setdefault("sig", {})
    for task in stream["tasks"]:
        chunk = task_chunk(task)
        s = _sig(chunk)
        if sigs.get(task["task_id"]) != s:
            chunks.append(chunk)
            sigs[task["task_id"]] = s
    return chunks


async def stop(slack: Any, rec: dict) -> None:
    st = rec.get("stream") or {}
    if st.get("state") != "open" or not rec.get("ts"):
        return
    try:
        await slack.stop_stream(channel=rec["channel"], ts=rec["ts"])
    except Exception:
        logger.info("a2ui-blockkit: chat.stopStream failed for %s", rec.get("surfaceId"), exc_info=True)
    st["state"] = "done"
    rec["stream"] = st


async def write(slack: Any, rec: dict, rendered: Any, clock=time.time) -> Optional[dict]:
    """Stream *rendered* if this surface streams; ``None`` = use the ordinary message path."""
    if not eligible(slack, rec, rendered):
        return None
    stream = rendered.stream
    st = dict(rec.get("stream") or {})
    try:
        if st.get("state") != "open":
            st = {"state": "open", "t": clock(), "title": "", "sig": {}}
            chunks = _changes(stream, st)
            authority = rec.get("authority") or {}
            resp = await slack.start_stream(channel=rec["channel"], thread_ts=rec["thread_ts"], chunks=chunks,
                                            task_display_mode=stream["mode"],
                                            recipient_user_id=authority.get("requester_id") or None,
                                            recipient_team_id=rec.get("team_id") or None) or {}
            if not resp.get("ts"):
                raise RuntimeError("chat.startStream returned no ts")
            rec["stream"] = st
            if all(t["status"] in TERMINAL for t in stream["tasks"]):
                rec["ts"] = resp["ts"]
                await stop(slack, rec)
            return resp
        if clock() - float(st.get("t") or 0) > STREAM_MAX_AGE:
            rec["stream"] = st
            await stop(slack, rec)
            return None  # an ordinary message now: chat.update draws the plan block
        chunks = _changes(stream, st)
        if chunks:
            await slack.append_stream(channel=rec["channel"], ts=rec["ts"], chunks=chunks)
        rec["stream"] = st
        if all(t["status"] in TERMINAL for t in stream["tasks"]):
            await stop(slack, rec)
        return {"ts": rec["ts"], "channel": rec["channel"]}
    except Exception:
        logger.info("a2ui-blockkit: streaming unavailable for %s; using chat.postMessage/update",
                    rec.get("surfaceId"), exc_info=True)
        if st.get("state") == "open" and rec.get("ts"):
            rec["stream"] = st
            await stop(slack, rec)
        else:
            rec["stream"] = {"state": "off"}
        return None
