"""a2ui-blockkit — render A2UI v1.0 (Agent-to-UI) surfaces as Slack Block Kit and route
interactions back to the agent. Framework-agnostic: bring a Slack client, a store, an agent sink.

Quick start::

    from a2ui_blockkit import SurfaceManager, Session, MemoryStore
    from a2ui_blockkit.slack import SlackSdkClient

    manager = SurfaceManager(SlackSdkClient(app.client), store=MemoryStore(), sink=my_sink)
    await manager.render(Session.slack(channel, thread_ts, user_id), messages)

Modules: :mod:`.renderer` (pure A2UI -> Block Kit), :mod:`.core` (surface state and flows),
:mod:`.manager` (high-level API), :mod:`.protocols` (host seams), :mod:`.stores`,
:mod:`.slack` (slack_sdk adapter), :mod:`.bolt` (slack_bolt listeners), :mod:`.tools`
(tool schemas, capabilities, agent guidance), :mod:`.catalog`, :mod:`.validate`,
:mod:`.functions`.
"""
from __future__ import annotations

from .catalog import BASIC_CATALOG_ID, COMPOSER_SLACK_CATALOG_ID, LEGACY_SLACK_CATALOG_ID, SLACK_CATALOG_ID
from .core import AgentEvent, Session, SlackOps
from .lint import lint_blocks
from .manager import InteractionResult, SurfaceManager
from .protocols import AgentSink, AllowList, Authorizer, SlackClient, SurfaceStore, anyone, requester_only
from .renderer import ACTION_PREFIX, MODAL_CALLBACK, Rendered, render_modal, render_surface
from .stores import JsonFileStore, MemoryStore
from .tools import (CAPABILITIES_SCHEMA, CAPABILITIES_TOOL, RENDER_SCHEMA, RENDER_TOOL, agent_guidance, capabilities,
                    tool_result)

__version__ = "0.1.1"

__all__ = [
    "ACTION_PREFIX", "BASIC_CATALOG_ID", "CAPABILITIES_SCHEMA", "CAPABILITIES_TOOL", "COMPOSER_SLACK_CATALOG_ID",
    "LEGACY_SLACK_CATALOG_ID", "MODAL_CALLBACK", "RENDER_SCHEMA", "RENDER_TOOL", "SLACK_CATALOG_ID", "AgentEvent",
    "AgentSink", "AllowList", "Authorizer", "InteractionResult", "JsonFileStore", "MemoryStore", "Rendered",
    "Session", "SlackClient", "SlackOps", "SurfaceManager", "SurfaceStore", "agent_guidance", "anyone",
    "capabilities", "lint_blocks", "render_modal", "render_surface", "requester_only", "tool_result", "__version__",
]
