# a2ui-blockkit

Render [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) (Agent-to-UI) surfaces as Slack
Block Kit and route interactions back to the agent. Framework-agnostic Python library: bring a
Slack client, a surface store and an agent sink.

Extracted from [hermes-a2ui-slack](https://github.com/kimjisub/hermes-a2ui-slack), which is now a
thin Hermes Agent adapter over this package.

```python
from a2ui_blockkit import SurfaceManager, Session, MemoryStore
from a2ui_blockkit.slack import SlackSdkClient

manager = SurfaceManager(SlackSdkClient(app.client), store=MemoryStore(), sink=my_sink)
await manager.render(Session.slack(channel, thread_ts, user_id), messages)
# slack_bolt: a2ui_blockkit.bolt.attach(app, manager)
```

See `examples/bolt_app.py` (Socket Mode app) and `examples/mcp_server.py` (MCP server for Claude
Code and other MCP agents). Full documentation follows in this README as the package grows.

License: MIT. Vendored A2UI files are Apache-2.0 (see `src/a2ui_blockkit/_vendor/README.md`).
