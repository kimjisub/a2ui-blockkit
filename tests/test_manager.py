"""SurfaceManager + SlackSdkClient + bolt glue with a fake slack_sdk-shaped client."""
import asyncio
import json
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def example(name):
    return json.loads((EXAMPLES / f"{name}.a2ui.json").read_text())


class FakeWebClient:
    """Async methods named like slack_sdk.web.async_client.AsyncWebClient."""

    def __init__(self):
        self.calls = []
        self._n = 0

    async def chat_postMessage(self, **kw):
        self._n += 1
        self.calls.append(("chat_postMessage", kw))
        return {"ok": True, "ts": f"1700000001.00010{self._n}", "channel": kw["channel"]}

    async def chat_update(self, **kw):
        self.calls.append(("chat_update", kw))
        return {"ok": True}

    async def chat_postEphemeral(self, **kw):
        self.calls.append(("chat_postEphemeral", kw))
        return {"ok": True}

    async def views_open(self, **kw):
        self.calls.append(("views_open", kw))
        return {"ok": True, "view": {"id": "V1"}}

    async def views_update(self, **kw):
        self.calls.append(("views_update", kw))
        return {"ok": True}


class SyncWebClient:
    """A synchronous WebClient look-alike (run in a worker thread by SlackSdkClient)."""

    def __init__(self):
        self.calls = []

    def chat_postMessage(self, **kw):
        self.calls.append(("chat_postMessage", kw))
        return {"ok": True, "ts": "1.1", "channel": kw["channel"]}


@pytest.fixture
def mgr(pkg):
    from a2ui_blockkit.slack import SlackSdkClient
    client = FakeWebClient()
    events = []
    m = pkg.SurfaceManager(SlackSdkClient(client), store=pkg.MemoryStore(),
                           sink=lambda key, text: events.append((key, text)) or True, throttle_interval=0)
    return m, client, events


def sess(pkg, user="UREQ"):
    return pkg.Session.slack("C1", "1699.0001", user, team_id="T1")


def click(ts, action_id, value, user="UREQ"):
    return {"type": "block_actions", "user": {"id": user}, "team": {"id": "T1"}, "channel": {"id": "C1"},
            "container": {"channel_id": "C1", "message_ts": ts}, "trigger_id": "trig",
            "message": {"ts": ts, "thread_ts": "1699.0001", "blocks": []}, "state": {"values": {}},
            "actions": [{"action_id": action_id, "value": value}]}


def test_session_slack_defaults(pkg):
    s = sess(pkg)
    assert (s.platform, s.chat_id, s.thread_id, s.actor_id, s.team_id) == ("slack", "C1", "1699.0001", "UREQ", "T1")
    assert s.session_key == "slack:T1:C1:1699.0001"


def test_render_posts_and_click_roundtrip_via_handle_interaction(pkg, mgr):
    m, client, events = mgr
    out = asyncio.run(m.render(sess(pkg), example("deploy_approval")))
    assert out["ok"] is True and out["surfaces"][0]["op"] == "posted"
    method, kw = client.calls[0]
    assert method == "chat_postMessage" and kw["channel"] == "C1" and kw["thread_ts"] == "1699.0001"
    assert kw["unfurl_links"] is False and len(kw["blocks"]) <= 50
    ts = "1700000001.000101"
    acked = []

    async def ack(**kw):
        acked.append(kw)

    res = asyncio.run(m.handle_interaction(click(ts, "a2ui:btn:approve", '{"c":"approve","p":""}'), ack))
    assert acked == [{}] and res.outcome == "injected"
    key, text = events[0]
    assert key == "slack:T1:C1:1699.0001" and text.startswith("[A2UI action] surface=deploy_approval_42 action=approve")
    assert client.calls[-1][0] == "chat_update"


def test_default_authorizer_refuses_other_users(pkg, mgr):
    m, client, events = mgr
    asyncio.run(m.render(sess(pkg), example("deploy_approval")))
    res = asyncio.run(m.handle_interaction(click("1700000001.000101", "a2ui:btn:hold", '{"c":"hold"}', user="UOTHER")))
    assert res.outcome == "refused" and events == []
    method, kw = client.calls[-1]
    assert method == "chat_postEphemeral" and kw["user"] == "UOTHER" and "UREQ" in kw["text"]


def test_render_reports_invalid_payload_and_integrity_errors(pkg, mgr):
    m, client, _ = mgr
    out = asyncio.run(m.render(sess(pkg), [{"version": "1.0", "nope": {}}]))
    assert out["ok"] is False and "invalid A2UI payload" in out["error"]
    out = asyncio.run(m.render(sess(pkg), [{"version": "1.0", "updateComponents": {"surfaceId": "x", "components": []}}]))
    assert out["ok"] is False and out["surfaces"] == [] and out["errors"][0]["error"]["code"] == "INTEGRITY_ERROR"
    assert client.calls == []


def test_render_surfaces_slack_rejection(pkg, mgr, monkeypatch):
    m, client, _ = mgr

    class Err(Exception):
        response = {"error": "channel_not_found", "response_metadata": {"messages": ["[ERROR] no such channel"]}}

    async def boom(**kw):
        raise Err("channel_not_found")

    monkeypatch.setattr(client, "chat_postMessage", boom)
    out = asyncio.run(m.render(sess(pkg), example("dinner_rsvp")))
    assert out["ok"] is False and "channel_not_found: [ERROR] no such channel" in out["error"]


def test_render_threadsafe_runs_on_another_loop(pkg, mgr):
    import threading
    m, client, _ = mgr
    loop = asyncio.new_event_loop()
    t = threading.Thread(target=loop.run_forever, daemon=True)
    t.start()
    try:
        out = m.render_threadsafe(loop, sess(pkg), example("dinner_rsvp"))
        assert out["ok"] is True
    finally:
        loop.call_soon_threadsafe(loop.stop)
        t.join(5)


def test_sync_webclient_runs_in_a_thread(pkg):
    from a2ui_blockkit.slack import SlackSdkClient
    c = SyncWebClient()
    resp = asyncio.run(SlackSdkClient(c).post_message(channel="C9", text="hi", blocks=[]))
    assert resp["ts"] == "1.1" and c.calls[0][1]["channel"] == "C9"


def test_client_factory_per_workspace(pkg):
    from a2ui_blockkit.slack import SlackSdkClient
    clients = {}

    def factory(team_id, channel):
        return clients.setdefault(team_id, SlackSdkClient(FakeWebClient()))

    m = pkg.SurfaceManager(factory, store=pkg.MemoryStore(), sink=lambda k, t: True, throttle_interval=0)
    asyncio.run(m.render(pkg.Session.slack("C1", "1.0", "U1", team_id="TA"), example("dinner_rsvp")))
    assert list(clients) == ["TA"] and clients["TA"].client.calls[0][0] == "chat_postMessage"


def test_handle_interaction_ignores_foreign_payloads(pkg, mgr):
    m, _, _ = mgr
    acked = []
    res = asyncio.run(m.handle_interaction({"type": "shortcut"}, lambda **kw: acked.append(kw)))
    assert res.outcome == "ignored" and acked == [{}]
    res = asyncio.run(m.handle_interaction(json.dumps({"type": "block_actions", "actions": [{"action_id": "other"}]})))
    assert res.outcome == "ignored"


def test_capabilities_payload(pkg, mgr):
    m, _, _ = mgr
    caps = m.capabilities()
    ids = caps["a2uiRendererCapabilities"]["1.0"]["supportedCatalogIds"]
    assert pkg.SLACK_CATALOG_ID in ids and pkg.LEGACY_SLACK_CATALOG_ID in ids and pkg.COMPOSER_SLACK_CATALOG_ID in ids


def test_bolt_attach_registers_listeners(pkg, mgr):
    from a2ui_blockkit.bolt import attach
    m, _, _ = mgr
    registered = []

    class AsyncApp:
        def action(self, matcher):
            return lambda fn: registered.append(("action", matcher, fn))

        def view(self, matcher):
            return lambda fn: registered.append(("view", matcher, fn))

        def options(self, matcher):
            return lambda fn: registered.append(("options", matcher, fn))

    attach(AsyncApp(), m)
    kinds = [(k, getattr(mt, "pattern", mt)) for k, mt, _ in registered]
    assert ("action", "^a2ui:") in kinds and ("view", "a2ui:modal") in kinds
    assert ("action", "auth_provider_connect") in kinds and ("action", "auth_provider_disconnect") in kinds
