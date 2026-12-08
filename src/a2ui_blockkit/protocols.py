"""The four seams a host plugs in. Everything else in the package is host-agnostic.

* :class:`SlackClient` — the Slack Web API calls the renderer makes. Use
  :class:`a2ui_blockkit.slack.SlackSdkClient` to wrap a ``slack_sdk`` ``AsyncWebClient`` or
  ``WebClient`` (what ``slack_bolt`` apps already have as ``app.client``).
* :class:`SurfaceStore` — where surface records live (:mod:`a2ui_blockkit.stores` has a JSON-file
  and an in-memory implementation).
* :class:`AgentSink` — how renderer -> agent events (a button press, an error, a request for an
  agent-side function) reach the agent: inject a user turn, push to a queue, call a webhook...
  A plain ``(session_key, text) -> bool`` callable also works.
* :class:`Authorizer` — who may press a surface's buttons: ``(authority, user_id) -> None`` to
  allow or a refusal message. ``authority`` is recorded when the surface is created
  (``{"requester_id", "requester_name", "chat_type", "approvers"}``).

All protocols are ``runtime_checkable`` structural types: no inheritance needed.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional, Protocol, runtime_checkable


@runtime_checkable
class SlackClient(Protocol):
    """Async Slack Web API surface used by the renderer. Every method returns the API response
    as a dict (``{"ok": True, "ts": ..., "channel": ...}``) and raises on an API error; the
    error's ``.response["error"]`` code is read when present (``slack_sdk.errors.SlackApiError``
    shape)."""

    async def post_message(self, *, channel: str, text: str, blocks: list, thread_ts: Optional[str] = None,
                           attachments: Optional[list] = None) -> dict: ...

    async def update_message(self, *, channel: str, ts: str, text: str, blocks: list,
                             attachments: Optional[list] = None) -> dict: ...

    async def delete_message(self, *, channel: str, ts: str) -> dict: ...

    async def post_ephemeral(self, *, channel: str, user: str, text: str, thread_ts: Optional[str] = None) -> dict: ...

    async def views_open(self, *, trigger_id: str, view: dict) -> dict: ...

    async def views_push(self, *, trigger_id: str, view: dict) -> dict: ...

    async def views_update(self, *, view_id: str, view: dict) -> dict: ...

    async def views_publish(self, *, user_id: str, view: dict) -> dict: ...


@runtime_checkable
class StreamingSlackClient(SlackClient, Protocol):
    """Optional: the agent streaming methods (``chat.startStream`` / ``appendStream`` /
    ``stopStream``). A client without them falls back to throttled ``chat.update``."""

    async def start_stream(self, *, channel: str, thread_ts: str, chunks: list, task_display_mode: str = "plan",
                           recipient_user_id: Optional[str] = None,
                           recipient_team_id: Optional[str] = None) -> dict: ...

    async def append_stream(self, *, channel: str, ts: str, chunks: list) -> dict: ...

    async def stop_stream(self, *, channel: str, ts: str, chunks: Optional[list] = None,
                          blocks: Optional[list] = None) -> dict: ...


@runtime_checkable
class SurfaceStore(Protocol):
    """``{key: record}`` persistence. Records are JSON-serialisable dicts."""

    def get(self, key: str) -> Optional[dict]: ...

    def put(self, key: str, record: dict) -> None: ...

    def delete(self, key: str) -> None: ...

    def items(self) -> Iterable[tuple[str, dict]]: ...

    def find_rpc(self, session_key: str, call_id: str) -> Optional[tuple[str, dict]]: ...

    def find_by_message(self, channel: str, ts: str) -> Optional[tuple[str, dict]]: ...

    def find_home(self, user_id: str) -> Optional[tuple[str, dict]]: ...


@runtime_checkable
class AgentSink(Protocol):
    """Receives :class:`a2ui_blockkit.core.AgentEvent` objects. Return ``True`` once the agent
    will see the event; ``False`` makes the renderer unfreeze the surface and tell the presser.

    Optional attribute ``undelivered_hint``: appended to the "could not deliver" notice."""

    def deliver(self, event: Any) -> bool: ...


@runtime_checkable
class Authorizer(Protocol):
    def __call__(self, authority: dict, user_id: str) -> Optional[str]: ...


# --- ready-made authorizers ---------------------------------------------------------------

def requester_only(authority: dict, user_id: str) -> Optional[str]:
    """Only the user whose turn created the surface may answer it (the default)."""
    who = (authority or {}).get("requester_id")
    if not who or user_id == who:
        return None
    return f"Only <@{who}> can answer this card."


def anyone(_authority: dict, _user_id: str) -> Optional[str]:
    """Everyone who can see the surface may answer it."""
    return None


class AllowList:
    """The requester plus a fixed set of user ids (e.g. on-call approvers)."""

    def __init__(self, user_ids: Iterable[str], include_requester: bool = True):
        self.user_ids = frozenset(user_ids)
        self.include_requester = include_requester

    def __call__(self, authority: dict, user_id: str) -> Optional[str]:
        if user_id in self.user_ids:
            return None
        if self.include_requester and user_id and user_id == (authority or {}).get("requester_id"):
            return None
        return "You are not allowed to answer this card."
