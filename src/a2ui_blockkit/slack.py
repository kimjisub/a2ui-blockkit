"""Adapter from ``slack_sdk`` clients to :class:`a2ui_blockkit.protocols.SlackClient`.

``SlackSdkClient(client)`` accepts a ``slack_sdk.web.async_client.AsyncWebClient`` (awaited
directly) or a synchronous ``slack_sdk.WebClient`` (run in a worker thread so the event loop is
never blocked). ``slack_sdk`` itself is not imported here: anything with the same method names
works, which keeps the core installable without it.

The streaming methods (``chat.startStream`` / ``chat.appendStream`` / ``chat.stopStream``) are
called through ``api_call`` so they work on SDK versions that predate dedicated helpers; a client
without ``api_call`` is treated as non-streaming.
"""
from __future__ import annotations

import asyncio
import inspect
from typing import Any, Optional


def _data(resp: Any) -> dict:
    if resp is None:
        return {}
    if isinstance(resp, dict):
        return resp
    data = getattr(resp, "data", None)
    if isinstance(data, dict):
        return data
    try:
        return dict(resp)
    except Exception:
        return {}


class SlackSdkClient:
    """Wrap a ``slack_sdk`` Web API client (async or sync)."""

    def __init__(self, client: Any, *, unfurl: bool = False):
        self.client = client
        self.unfurl = unfurl

    async def _call(self, method: str, **kwargs: Any) -> dict:
        fn = getattr(self.client, method)
        if inspect.iscoroutinefunction(fn):
            return _data(await fn(**kwargs))
        result = await asyncio.to_thread(fn, **kwargs)
        if inspect.isawaitable(result):  # a sync-looking wrapper around an async client
            result = await result
        return _data(result)

    async def post_message(self, *, channel: str, text: str, blocks: list, thread_ts: Optional[str] = None,
                           attachments: Optional[list] = None) -> dict:
        kw: dict[str, Any] = {"channel": channel, "text": text, "blocks": blocks}
        if thread_ts:
            kw["thread_ts"] = thread_ts
        if attachments:
            kw["attachments"] = attachments
        if not self.unfurl:
            kw.update(unfurl_links=False, unfurl_media=False)
        return await self._call("chat_postMessage", **kw)

    async def update_message(self, *, channel: str, ts: str, text: str, blocks: list,
                             attachments: Optional[list] = None) -> dict:
        # Always send attachments: an edit without them would keep a colour Card's old attachment.
        return await self._call("chat_update", channel=channel, ts=ts, text=text, blocks=blocks,
                                attachments=attachments or [])

    async def delete_message(self, *, channel: str, ts: str) -> dict:
        return await self._call("chat_delete", channel=channel, ts=ts)

    async def post_ephemeral(self, *, channel: str, user: str, text: str, thread_ts: Optional[str] = None) -> dict:
        kw: dict[str, Any] = {"channel": channel, "user": user, "text": text}
        if thread_ts:
            kw["thread_ts"] = thread_ts
        return await self._call("chat_postEphemeral", **kw)

    async def views_open(self, *, trigger_id: str, view: dict) -> dict:
        return await self._call("views_open", trigger_id=trigger_id, view=view)

    async def views_push(self, *, trigger_id: str, view: dict) -> dict:
        return await self._call("views_push", trigger_id=trigger_id, view=view)

    async def views_update(self, *, view_id: str, view: dict) -> dict:
        return await self._call("views_update", view_id=view_id, view=view)

    async def views_publish(self, *, user_id: str, view: dict) -> dict:
        return await self._call("views_publish", user_id=user_id, view=view)

    # --- streaming (chat.startStream / appendStream / stopStream) -----------------------
    @property
    def supports_streaming(self) -> bool:
        return callable(getattr(self.client, "chat_startStream", None)) or callable(getattr(self.client, "api_call", None))

    async def _stream(self, sdk_method: str, api_method: str, body: dict) -> dict:
        body = {k: v for k, v in body.items() if v is not None}
        if callable(getattr(self.client, sdk_method, None)):  # slack_sdk >= 3.37 helpers
            return await self._call(sdk_method, **body)
        return await self._call("api_call", api_method=api_method, json=body)

    async def start_stream(self, *, channel: str, thread_ts: str, chunks: list, task_display_mode: str = "plan",
                           recipient_user_id: Optional[str] = None, recipient_team_id: Optional[str] = None) -> dict:
        return await self._stream("chat_startStream", "chat.startStream", {
            "channel": channel, "thread_ts": thread_ts, "chunks": chunks, "task_display_mode": task_display_mode,
            "recipient_user_id": recipient_user_id, "recipient_team_id": recipient_team_id})

    async def append_stream(self, *, channel: str, ts: str, chunks: list) -> dict:
        return await self._stream("chat_appendStream", "chat.appendStream", {"channel": channel, "ts": ts,
                                                                             "chunks": chunks})

    async def stop_stream(self, *, channel: str, ts: str, chunks: Optional[list] = None,
                          blocks: Optional[list] = None) -> dict:
        return await self._stream("chat_stopStream", "chat.stopStream", {"channel": channel, "ts": ts,
                                                                         "chunks": chunks or None,
                                                                         "blocks": blocks or None})
