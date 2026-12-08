"""Progressive rendering: coalesced envelopes, per-frame edits, throttled chat.update."""
import asyncio
import json

BASIC = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"


def stream():
    msgs = [{"version": "1.0", "createSurface": {"surfaceId": "dash", "catalogId": BASIC, "components": [
        {"id": "root", "component": "Column", "children": ["title"]},
        {"id": "title", "component": "Text", "text": "# Loading…"}]}}]
    for i in range(3):
        msgs.append({"version": "1.0", "updateComponents": {"surfaceId": "dash", "components": [
            {"id": "root", "component": "Column", "children": ["title"] + [f"r{j}" for j in range(i + 1)]},
            {"id": f"r{i}", "component": "Text", "text": f"row {i}"}]}})
    return msgs


class Recorder:
    def __init__(self):
        self.calls = []

    async def post(self, **kw):
        self.calls.append(("post", kw))
        return {"ts": "1.1", "channel": kw["channel"]}

    async def update(self, **kw):
        self.calls.append(("update", kw))
        return {}

    def ops(self, core):
        return core.SlackOps(post=self.post, update=self.update, ephemeral=self.update)


def fake_throttle(core):
    now, slept = [0.0], []

    async def sleep(d):
        slept.append(round(d, 3))
        now[0] += d

    return core.Throttle(interval=1.0, clock=lambda: now[0], sleep=sleep), slept


def test_envelopes_in_one_call_are_coalesced(core, tmp_path):
    store, rec = core.SurfaceStore(tmp_path / "s.json"), Recorder()
    sess = core.Session("slack", "C1", "1.0", "sk", "U1", "Ada")
    plan = core.plan_messages(store, sess, core.parse_messages(stream()))
    asyncio.run(core.commit(store, sess, plan.work, rec.ops(core)))
    assert [c[0] for c in rec.calls] == ["post"]
    assert [b["text"]["text"] for b in rec.calls[0][1]["blocks"][1:]] == ["row 0", "row 1", "row 2"]


def test_progressive_frames_post_once_then_edit_with_throttle(core, tmp_path):
    store, rec = core.SurfaceStore(tmp_path / "s.json"), Recorder()
    sess = core.Session("slack", "C1", "1.0", "sk", "U1", "Ada")
    plan = core.plan_messages(store, sess, core.parse_messages(stream()), frames=True)
    assert len(plan.frames) == 4
    throttle, slept = fake_throttle(core)

    async def run():
        for i, frame in enumerate(plan.frames):
            await core.commit(store, sess, frame, rec.ops(core), throttle=throttle, continuing=i > 0)

    asyncio.run(run())
    assert [c[0] for c in rec.calls] == ["post", "update", "update", "update"]
    assert [len(c[1]["blocks"]) for c in rec.calls] == [1, 2, 3, 4]
    assert slept == [1.0, 1.0, 1.0]  # one card edit per second


def test_manager_progressive_flag(pkg, core, monkeypatch):
    from a2ui_blockkit.slack import SlackSdkClient
    rec = Recorder()

    class Client:
        async def chat_postMessage(self, **kw):
            return await rec.post(**kw) | {"ok": True}

        async def chat_update(self, **kw):
            return await rec.update(**kw)

    throttle, slept = fake_throttle(core)
    mgr = pkg.SurfaceManager(SlackSdkClient(Client()), store=pkg.MemoryStore(), sink=lambda k, t: True)
    mgr.throttle = throttle
    out = asyncio.run(mgr.render(core.Session("slack", "C1", "1.0", "sk", "U1", "Ada"), stream(), progressive=True))
    assert out["ok"] is True and out["surfaces"][0]["op"] == "updated"
    assert [c[0] for c in rec.calls] == ["post", "update", "update", "update"] and slept == [1.0, 1.0, 1.0]
