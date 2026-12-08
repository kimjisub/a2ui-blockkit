"""MCP server: let Claude Code (or any MCP client) post A2UI cards to Slack and read the clicks.

    pip install "a2ui-blockkit[mcp] @ git+https://github.com/kimjisub/a2ui-blockkit"
    export SLACK_BOT_TOKEN=xoxb-...        # chat:write (+ links.embed:write for video blocks)
    export SLACK_APP_TOKEN=xapp-...        # Socket Mode app-level token (connections:write)
    export A2UI_SLACK_CHANNEL=C0123456789  # default conversation (optional)
    python examples/mcp_server.py          # speaks MCP over stdio

Claude Code: ``claude mcp add a2ui-slack -- python /path/to/examples/mcp_server.py`` (pass the env
with ``-e KEY=value``).

Tools
-----
``a2ui_render(messages, channel?, thread_ts?, user_id?, progressive?)``
    Apply A2UI v1.0 envelopes and post / edit the cards in ``channel`` (thread ``thread_ts``).
    ``user_id``: the Slack user allowed to press the buttons (omit = anyone in the channel).
``a2ui_capabilities()``
    Catalogs, Slack limits and the authoring guide.
``a2ui_events(wait_seconds=0, surface_id?, max_events=20)``
    Collect button presses, modal submits, errors and ``callAgentFunction`` requests. Waits up to
    ``wait_seconds`` (max 50) for the first event.

How clicks come back — and the limits
-------------------------------------
MCP is request/response: a server cannot start a new turn in the client. Slack interactions
arrive over Socket Mode into an in-memory queue, and the agent has to *pull* them with
``a2ui_events``. Typical flow: render a card, then call ``a2ui_events(wait_seconds=45)`` and loop
while the user decides. If the agent ends its turn, presses wait in the queue (not in Slack) until
the next ``a2ui_events`` call; they are lost if this process exits. One process should own the
Socket Mode connection per Slack app (several would each receive a share of the events).
The surface store is in memory too, unless ``A2UI_STATE_FILE`` names a JSON file.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))  # run from a checkout

from mcp.server.fastmcp import FastMCP  # noqa: E402
from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler  # noqa: E402
from slack_bolt.async_app import AsyncApp  # noqa: E402

from a2ui_blockkit import JsonFileStore, MemoryStore, Session, SurfaceManager, anyone  # noqa: E402
from a2ui_blockkit.bolt import attach  # noqa: E402
from a2ui_blockkit.protocols import requester_only  # noqa: E402
from a2ui_blockkit.sinks import QueueSink  # noqa: E402
from a2ui_blockkit.slack import SlackSdkClient  # noqa: E402
from a2ui_blockkit.tools import CAPABILITIES_SCHEMA, RENDER_SCHEMA, agent_guidance  # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stderr)  # stdout is the MCP channel

app = AsyncApp(token=os.environ.get("SLACK_BOT_TOKEN"))
sink = QueueSink()
state = os.environ.get("A2UI_STATE_FILE")
manager = SurfaceManager(SlackSdkClient(app.client), store=JsonFileStore(state) if state else MemoryStore(),
                         sink=sink,
                         authorizer=lambda authority, user: (requester_only if authority.get("requester_id")
                                                             else anyone)(authority, user))
attach(app, manager)
# MCP server instructions reach the client's system prompt (Claude Code shows them every turn), so
# the model knows when a card beats text even before it lists the tools.
mcp = FastMCP("a2ui-slack", instructions=agent_guidance(compact=True))


def _session(channel: Optional[str], thread_ts: Optional[str], user_id: Optional[str]) -> Session:
    ch = channel or os.environ.get("A2UI_SLACK_CHANNEL") or ""
    if not ch:
        raise ValueError("no channel: pass channel or set A2UI_SLACK_CHANNEL")
    ts = thread_ts or os.environ.get("A2UI_SLACK_THREAD_TS") or ""
    return Session.slack(ch, ts, user_id or "", session_key=f"mcp:{ch}:{ts}")


@mcp.tool(name="a2ui_render", description=RENDER_SCHEMA["description"]
          + "\nMCP: target the conversation with channel / thread_ts (defaults from the server env); user_id "
            "limits who may press. Collect presses with a2ui_events.")
async def a2ui_render(messages: list[dict[str, Any]], channel: Optional[str] = None, thread_ts: Optional[str] = None,
                      user_id: Optional[str] = None, progressive: bool = False) -> dict:
    try:
        session = _session(channel, thread_ts, user_id)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    out = await manager.render(session, messages, progressive=progressive)
    out["next"] = "Call a2ui_events(wait_seconds=45) to receive button presses on these cards."
    return out


@mcp.tool(name="a2ui_capabilities", description=CAPABILITIES_SCHEMA["description"])
async def a2ui_capabilities() -> dict:
    return manager.capabilities()


@mcp.tool(name="a2ui_events", description=(
    "Collect renderer -> agent events from the Slack cards: button presses / modal submits (kind 'action'), "
    "errors, and callAgentFunction requests (answer them with an agentFunctionResponse in a2ui_render). "
    "Waits up to wait_seconds (max 50) for the first event; returns [] on timeout."))
async def a2ui_events(wait_seconds: float = 0, surface_id: Optional[str] = None, max_events: int = 20) -> dict:
    events = await sink.poll(min(max(wait_seconds, 0), 50), max(1, min(max_events, 100)), surface_id=surface_id)
    return {"events": events, "pending": len(sink)}


async def main() -> None:
    handler = AsyncSocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    await handler.connect_async()
    try:
        await mcp.run_stdio_async()
    finally:
        sink.closed = True
        await handler.close_async()


if __name__ == "__main__":
    asyncio.run(main())
