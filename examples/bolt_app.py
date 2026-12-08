"""A runnable slack_bolt app (Socket Mode) that posts A2UI cards and routes the clicks.

    pip install "a2ui-blockkit[bolt] @ git+https://github.com/kimjisub/a2ui-blockkit"
    export SLACK_BOT_TOKEN=xoxb-...   # scopes: app_mentions:read, chat:write
    export SLACK_APP_TOKEN=xapp-...   # Socket Mode, connections:write; enable Interactivity
    python examples/bolt_app.py

Mention the bot (``@bot deploy`` / ``@bot rsvp``) and it answers in the thread with one of the
example cards. A press goes to :class:`EchoAgent` — a stand-in for your agent — which replies in
the thread and closes the card. Swap ``EchoAgent.deliver`` for a call into your agent framework.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))  # run from a checkout

from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler  # noqa: E402
from slack_bolt.async_app import AsyncApp  # noqa: E402

from a2ui_blockkit import AgentEvent, MemoryStore, Session, SurfaceManager  # noqa: E402
from a2ui_blockkit.bolt import attach  # noqa: E402
from a2ui_blockkit.slack import SlackSdkClient  # noqa: E402

logging.basicConfig(level=logging.INFO)
app = AsyncApp(token=os.environ.get("SLACK_BOT_TOKEN"))


class EchoAgent:
    """Receives renderer -> agent events. A real host would start an agent turn here."""

    def deliver(self, event: AgentEvent) -> bool:
        asyncio.get_running_loop().create_task(self.answer(event))
        return True

    async def answer(self, event: AgentEvent) -> None:
        _, channel, thread_ts = event.session_key.rsplit(":", 2)
        if event.kind == "action":
            action = event.messages[0]["action"]
            await app.client.chat_postMessage(channel=channel, thread_ts=thread_ts or None,
                                              text=f"Got `{action['name']}` with `{json.dumps(action['context'])}`")
            session = Session.slack(channel, thread_ts, event.user_id, session_key=event.session_key)
            await manager.render(session, [{"version": "1.0", "deleteSurface": {"surfaceId": event.surface_id}}])
        else:
            logging.info("agent event %s: %s", event.kind, event.text)


manager = SurfaceManager(SlackSdkClient(app.client), store=MemoryStore(), sink=EchoAgent())
attach(app, manager)


@app.event("app_mention")
async def on_mention(event, say):
    name = "dinner_rsvp" if "rsvp" in (event.get("text") or "") else "deploy_approval"
    messages = json.loads((HERE / f"{name}.a2ui.json").read_text(encoding="utf-8"))
    thread_ts = event.get("thread_ts") or event["ts"]
    session = Session.slack(event["channel"], thread_ts, event.get("user", ""), team_id=event.get("team", ""))
    result = await manager.render(session, messages)
    if not result.get("ok"):
        await say(text=f"Could not render the card: {result.get('error') or result.get('errors')}", thread_ts=thread_ts)


async def main() -> None:
    await AsyncSocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start_async()


if __name__ == "__main__":
    asyncio.run(main())
