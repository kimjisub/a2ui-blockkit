"""High-level API: :class:`SurfaceManager` renders A2UI messages into Slack and turns Slack
interactions back into agent events.

    from slack_sdk.web.async_client import AsyncWebClient
    from a2ui_blockkit import SurfaceManager, Session, MemoryStore
    from a2ui_blockkit.slack import SlackSdkClient

    manager = SurfaceManager(SlackSdkClient(AsyncWebClient(token)), store=MemoryStore(),
                             sink=lambda session_key, text: queue.put_nowait((session_key, text)) or True)
    result = await manager.render(Session.slack("C123", "1700000000.000100", "U123"), messages)

    # in a slack_bolt handler (action or view_submission):
    await manager.handle_interaction(body, ack)

Nothing here imports Slack SDKs or a chat framework.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional, Union

from . import core
from .protocols import SlackClient, requester_only
from .renderer import ACTION_PREFIX, MODAL_CALLBACK
from .stores import MemoryStore
from .tools import capabilities as _capabilities
from .tools import slack_error, tool_result

logger = logging.getLogger(__name__)

ClientFactory = Callable[[str, str], SlackClient]   # (team_id, channel) -> client
ACTION_PATTERN = re.compile("^" + re.escape(ACTION_PREFIX))
AUTH_PROVIDER_ACTIONS = ("auth_provider_connect", "auth_provider_disconnect")


@dataclass
class InteractionResult:
    """What :meth:`SurfaceManager.handle_interaction` did: the ack body (``None`` = empty ack) and
    a short outcome code per handled action."""
    ack: Optional[dict]
    outcome: str


class SurfaceManager:
    """Render A2UI surfaces as Slack messages / modals / App Home views and route interactions.

    ``client``: a :class:`~a2ui_blockkit.protocols.SlackClient`, or a factory
    ``(team_id, channel) -> SlackClient`` for multi-workspace hosts.
    ``store``: surface records (default :class:`~a2ui_blockkit.stores.MemoryStore`).
    ``sink``: where renderer -> agent events go (``AgentSink`` or ``(session_key, text) -> bool``).
    ``authorizer``: who may press (default: the requester only).
    ``throttle_interval``: minimum seconds between edits of one message (Slack: ~1/s).
    """

    def __init__(self, client: Union[SlackClient, ClientFactory], *, store: Any = None, sink: Any = None,
                 authorizer: Optional[Callable[[dict, str], Optional[str]]] = None,
                 throttle_interval: float = 1.0, timeout: float = 30.0, streaming: bool = True):
        self._client = client
        self.streaming = streaming   # Plan / TaskCard roots stream via chat.*Stream when the client can
        self.store = store if store is not None else MemoryStore()
        self.sink = sink
        self.authorizer = authorizer or requester_only
        self.throttle = core.Throttle(interval=throttle_interval)
        self.timeout = timeout

    # --- Slack ----------------------------------------------------------------------------
    def client_for(self, team_id: str = "", channel: str = "") -> SlackClient:
        c = self._client
        if callable(c) and not hasattr(c, "post_message"):
            return c(team_id, channel)  # type: ignore[call-arg]
        return c  # type: ignore[return-value]

    def ops(self, team_id: str = "") -> core.SlackOps:
        """The :class:`core.SlackOps` coroutine set over :meth:`client_for`."""
        mgr = self

        async def post(*, channel, thread_ts, text, blocks, attachments=None):
            resp = await mgr.client_for(team_id, channel).post_message(
                channel=channel, thread_ts=thread_ts, text=text, blocks=blocks, attachments=attachments)
            return {"ts": resp.get("ts"), "channel": resp.get("channel") or channel}

        async def update(*, channel, ts, text, blocks, attachments=None):
            await mgr.client_for(team_id, channel).update_message(channel=channel, ts=ts, text=text, blocks=blocks,
                                                                  attachments=attachments)
            return {}

        async def ephemeral(*, channel, user, text, thread_ts=None):
            try:
                await mgr.client_for(team_id, channel).post_ephemeral(channel=channel, user=user, text=text,
                                                                      thread_ts=thread_ts)
            except Exception:
                logger.warning("a2ui-blockkit: ephemeral notice failed", exc_info=True)
            return {}

        async def open_view(*, trigger_id, view):
            return await mgr.client_for(team_id).views_open(trigger_id=trigger_id, view=view)

        async def update_view(*, view_id, view):
            return await mgr.client_for(team_id).views_update(view_id=view_id, view=view)

        async def push_view(*, trigger_id, view):
            return await mgr.client_for(team_id).views_push(trigger_id=trigger_id, view=view)

        async def publish_view(*, user_id, view):
            return await mgr.client_for(team_id).views_publish(user_id=user_id, view=view)

        client = mgr.client_for(team_id)
        can_stream = self.streaming and all(callable(getattr(client, m, None)) for m in
                                            ("start_stream", "append_stream", "stop_stream")) \
            and getattr(client, "supports_streaming", True) is not False

        async def start_stream(*, channel, thread_ts, chunks, task_display_mode="plan", recipient_user_id=None,
                               recipient_team_id=None):
            return await mgr.client_for(team_id, channel).start_stream(
                channel=channel, thread_ts=thread_ts, chunks=chunks, task_display_mode=task_display_mode,
                recipient_user_id=recipient_user_id, recipient_team_id=recipient_team_id or team_id or None)

        async def append_stream(*, channel, ts, chunks):
            return await mgr.client_for(team_id, channel).append_stream(channel=channel, ts=ts, chunks=chunks)

        async def stop_stream(*, channel, ts, chunks=None, blocks=None):
            return await mgr.client_for(team_id, channel).stop_stream(channel=channel, ts=ts, chunks=chunks, blocks=blocks)

        return core.SlackOps(post=post, update=update, ephemeral=ephemeral, open_view=open_view,
                             update_view=update_view, push_view=push_view, publish_view=publish_view,
                             start_stream=start_stream if can_stream else None,
                             append_stream=append_stream if can_stream else None,
                             stop_stream=stop_stream if can_stream else None)

    # --- agent -> Slack ---------------------------------------------------------------------
    async def render(self, session: core.Session, messages: Any, *, progressive: bool = False) -> dict:
        """Apply A2UI envelopes for *session* and post / edit its Slack messages.

        Returns the ``a2ui_render`` tool reply (``{"ok", "surfaces", "errors"?, "rendererToAgent"?}``).
        Invalid payloads and Slack rejections come back as ``{"ok": false, "error": ...}``."""
        try:
            parsed = core.parse_messages(messages)
            plan = core.plan_messages(self.store, session, parsed, frames=progressive)
        except (ValueError, TypeError) as exc:
            return {"ok": False, "error": f"invalid A2UI payload: {exc}"}
        frames = plan.frames if progressive and plan.frames else [plan.work]
        ops = self.ops(session.team_id)
        try:
            results: list[dict] = []
            for i, frame in enumerate(frames):
                results = await core.commit(self.store, session, frame, ops, throttle=self.throttle, continuing=i > 0)
            responses = await core.run_renderer_calls(plan, session, ops)
        except Exception as exc:
            return {"ok": False, "error": f"Slack rejected the card: {slack_error(exc)}",
                    "hint": "fix the components (Block Kit limits) and call again; nothing else changed"}
        return tool_result(plan, results, responses)

    def render_threadsafe(self, loop: asyncio.AbstractEventLoop, session: core.Session, messages: Any, *,
                          progressive: bool = False, timeout: Optional[float] = None) -> dict:
        """Run :meth:`render` on *loop* (e.g. the Slack app's loop) from another thread and wait."""
        future = asyncio.run_coroutine_threadsafe(self.render(session, messages, progressive=progressive), loop)
        wait = timeout if timeout is not None else self.timeout + 20 * self.throttle.interval
        try:
            return future.result(timeout=wait)
        except Exception as exc:
            future.cancel()
            return {"ok": False, "error": f"Slack rejected the card: {slack_error(exc)}",
                    "hint": "fix the components (Block Kit limits) and call again; nothing else changed"}

    def capabilities(self, include_guidance: bool = True) -> dict:
        return _capabilities(include_guidance)

    # --- Slack -> agent -----------------------------------------------------------------------
    async def handle_action(self, body: dict, action: Optional[dict] = None) -> str:
        """A ``block_actions`` payload (after ``ack()``). Returns an outcome code."""
        action = action if action is not None else ((body.get("actions") or [{}])[0])
        team_id = (body.get("team") or {}).get("id") or ""
        return await core.handle_click(body, action, store=self.store, slack=self.ops(team_id), inject=self.sink,
                                       authorize=self.authorizer, throttle=self.throttle)

    async def handle_options(self, body: dict) -> dict:
        """A ``block_suggestion`` payload (external select typeahead): the ack body ``{"options": [...]}``."""
        try:
            return core.handle_options(body, store=self.store)
        except Exception:
            logger.warning("a2ui-blockkit: block_suggestion failed", exc_info=True)
            return {"options": []}

    async def handle_view_submission(self, body: dict) -> tuple[Optional[dict], Optional[Callable[[], Awaitable[str]]]]:
        """A ``view_submission`` of an A2UI modal: ``(ack payload, follow-up)``. Ack with the
        payload within 3 s, then await the follow-up (it starts the agent turn)."""
        team_id = (body.get("team") or {}).get("id") or ""
        return await core.handle_view_submission(body, store=self.store, slack=self.ops(team_id), inject=self.sink,
                                                 authorize=self.authorizer)

    async def handle_interaction(self, payload: Any, ack: Optional[Callable[..., Any]] = None) -> InteractionResult:
        """One entry for every Slack interaction payload this renderer owns.

        ``payload``: the interaction body (a dict, or the raw ``payload`` JSON string of the HTTP
        request). ``ack``: optional slack_bolt-style ``ack(**body)``; it is called as early as
        possible (before the agent turn starts). Payloads that are not ours are acked empty."""
        body = json.loads(payload) if isinstance(payload, str) else (payload or {})
        kind = body.get("type")

        async def do_ack(data: Optional[dict] = None) -> None:
            if ack is None:
                return
            res = ack(**data) if data else ack()
            if asyncio.iscoroutine(res):
                await res

        if kind == "block_actions":
            await do_ack()
            outcomes = []
            for action in body.get("actions") or []:
                aid = str(action.get("action_id") or "")
                if ACTION_PATTERN.match(aid) or aid in AUTH_PROVIDER_ACTIONS:
                    outcomes.append(await self.handle_action(body, action))
            return InteractionResult(None, ",".join(outcomes) or "ignored")
        if kind == "block_suggestion" and ACTION_PATTERN.match(str(body.get("action_id") or "")):
            data = await self.handle_options(body)
            await do_ack(data)
            return InteractionResult(data, f"options:{len(data.get('options') or [])}")
        if kind == "view_submission" and ((body.get("view") or {}).get("callback_id") == MODAL_CALLBACK):
            data, follow = await self.handle_view_submission(body)
            await do_ack(data)
            outcome = "acked"
            if follow is not None:
                outcome = await follow()
            return InteractionResult(data, outcome)
        await do_ack()
        return InteractionResult(None, "ignored")
