"""slack_bolt glue: register the interaction listeners a :class:`SurfaceManager` needs.

    from slack_bolt.async_app import AsyncApp
    from a2ui_blockkit.bolt import attach

    app = AsyncApp(token=...)
    attach(app, manager)

Works with ``slack_bolt.async_app.AsyncApp`` (handlers awaited on the app's loop) and the
synchronous ``slack_bolt.App`` (each interaction runs the async manager with ``asyncio.run`` in
Bolt's worker thread; use ``SlackSdkClient(WebClient(...))`` there). ``slack_bolt`` is not
imported; the app object only needs ``action`` / ``view`` / ``options`` decorators.
"""
from __future__ import annotations

import asyncio
import inspect
from typing import Any

from .manager import ACTION_PATTERN, AUTH_PROVIDER_ACTIONS, SurfaceManager
from .renderer import MODAL_CALLBACK


def _is_async_app(app: Any) -> bool:
    return type(app).__name__.startswith("Async") or inspect.iscoroutinefunction(getattr(app, "async_dispatch", None))


def attach(app: Any, manager: SurfaceManager) -> None:
    """Register ``block_actions`` (``a2ui:*`` and the fixed auth-provider action ids),
    ``view_submission`` (``a2ui:modal``) and ``block_suggestion`` (``a2ui:*``) listeners."""
    if _is_async_app(app):
        async def on_action(ack, body):
            await manager.handle_interaction(body, ack)

        async def on_view(ack, body):
            await manager.handle_interaction(body, ack)

        app.action(ACTION_PATTERN)(on_action)
        for aid in AUTH_PROVIDER_ACTIONS:
            app.action(aid)(on_action)
        app.view(MODAL_CALLBACK)(on_view)
        if hasattr(manager, "handle_options") and hasattr(app, "options"):
            async def on_options(ack, body):
                await ack(**(await manager.handle_options(body)))
            app.options(ACTION_PATTERN)(on_options)
        return

    def run(coro: Any) -> Any:
        return asyncio.run(coro)

    def on_action_sync(ack, body):
        ack()
        run(manager.handle_interaction(body))

    def on_view_sync(ack, body):
        data, follow = run(manager.handle_view_submission(body))
        ack(**data) if data else ack()
        if follow is not None:
            run(follow())

    app.action(ACTION_PATTERN)(on_action_sync)
    for aid in AUTH_PROVIDER_ACTIONS:
        app.action(aid)(on_action_sync)
    app.view(MODAL_CALLBACK)(on_view_sync)
    if hasattr(manager, "handle_options") and hasattr(app, "options"):
        def on_options_sync(ack, body):
            ack(**run(manager.handle_options(body)))
        app.options(ACTION_PATTERN)(on_options_sync)
