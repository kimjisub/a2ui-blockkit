"""The runnable examples import and expose what their docstrings promise (no network)."""
import asyncio
import importlib.util
import json
import sys
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def load(name, monkeypatch):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.setenv("SLACK_APP_TOKEN", "xapp-test")
    spec = importlib.util.spec_from_file_location(f"example_{name}", EXAMPLES / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_queue_sink_drain_and_poll(pkg):
    from a2ui_blockkit.sinks import QueueSink
    sink = QueueSink(maxlen=3)
    for i in range(4):
        assert sink.deliver(pkg.AgentEvent("k", "action", f"t{i}", surface_id="a" if i % 2 else "b"))
    assert len(sink) == 3  # oldest dropped
    assert [e["text"] for e in sink.drain(surface_id="a")] == ["t1", "t3"]
    assert [e["text"] for e in asyncio.run(sink.poll(0))] == ["t2"]
    assert asyncio.run(sink.poll(0.3, interval=0.05)) == []
    sink.closed = True
    assert sink.deliver(pkg.AgentEvent("k", "action", "x")) is False


def test_mcp_server_tools(monkeypatch, pkg):
    pytest.importorskip("mcp")
    pytest.importorskip("slack_bolt")
    mod = load("mcp_server", monkeypatch)
    tools = {t.name: t for t in asyncio.run(mod.mcp.list_tools())}
    assert set(tools) == {"a2ui_render", "a2ui_capabilities", "a2ui_events"}
    assert "createSurface" in tools["a2ui_render"].description
    # no channel configured -> a clear error, no Slack call
    monkeypatch.delenv("A2UI_SLACK_CHANNEL", raising=False)
    out = asyncio.run(mod.a2ui_render([{"version": "1.0", "deleteSurface": {"surfaceId": "x"}}]))
    assert out == {"ok": False, "error": "no channel: pass channel or set A2UI_SLACK_CHANNEL"}
    # events queued by a click come back through a2ui_events
    mod.sink.deliver(pkg.AgentEvent("mcp:C1:", "action", "[A2UI action] surface=s action=go context={}",
                                    [{"version": "1.0", "action": {"name": "go"}}], "s", "U1"))
    got = asyncio.run(mod.a2ui_events(wait_seconds=0))
    assert got["pending"] == 0 and got["events"][0]["messages"][0]["action"]["name"] == "go"
    caps = asyncio.run(mod.a2ui_capabilities())
    assert pkg.SLACK_CATALOG_ID in caps["a2uiRendererCapabilities"]["1.0"]["supportedCatalogIds"]


def test_mcp_render_posts_with_fake_client(monkeypatch, pkg):
    pytest.importorskip("mcp")
    pytest.importorskip("slack_bolt")
    mod = load("mcp_server", monkeypatch)
    calls = []

    class Fake:
        async def chat_postMessage(self, **kw):
            calls.append(kw)
            return {"ok": True, "ts": "5.5", "channel": kw["channel"]}

    from a2ui_blockkit.slack import SlackSdkClient
    monkeypatch.setattr(mod.manager, "_client", SlackSdkClient(Fake()))
    msgs = json.loads((EXAMPLES / "dinner_rsvp.a2ui.json").read_text())
    out = asyncio.run(mod.a2ui_render(msgs, channel="C9", thread_ts="1.0"))
    assert out["ok"] is True and calls[0]["channel"] == "C9" and calls[0]["thread_ts"] == "1.0"


def test_bolt_app_imports(monkeypatch):
    pytest.importorskip("slack_bolt")
    mod = load("bolt_app", monkeypatch)
    assert mod.manager.sink is not None and callable(mod.on_mention)
