import asyncio
import json
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class FakeSlack:
    def __init__(self, fail_post=None):
        self.calls = []
        self.fail_post = fail_post
        self._n = 0

    async def post(self, *, channel, thread_ts, text, blocks):
        if self.fail_post:
            raise self.fail_post
        self._n += 1
        self.calls.append(("post", channel, thread_ts, text, blocks))
        return {"ts": f"1700000000.00{self._n}", "channel": channel}

    async def update(self, *, channel, ts, text, blocks):
        self.calls.append(("update", channel, ts, text, blocks))
        return {}

    async def ephemeral(self, *, channel, user, text, thread_ts=None):
        self.calls.append(("ephemeral", channel, user, text))
        return {}

    def ops(self, core):
        return core.SlackOps(post=self.post, update=self.update, ephemeral=self.ephemeral)


def session(core, **kw):
    base = dict(platform="slack", chat_id="C1", thread_id="1699.0001", session_key="agent:main:slack:group:C1:1699.0001",
                actor_id="UREQUESTER", actor_name="Ada", chat_type="group", team_id="T1")
    base.update(kw)
    return core.Session(**base)


def example(name):
    return json.loads((EXAMPLES / f"{name}.a2ui.json").read_text())


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def store(core, tmp_path):
    return core.SurfaceStore(tmp_path / "surfaces.json")


def create(core, store, slack, name="deploy_approval", sess=None):
    sess = sess or session(core)
    plan = core.plan_messages(store, sess, core.parse_messages(example(name)))
    return run(core.commit(store, sess, plan.work, slack.ops(core))), plan


def click_body(rec_ts, action_id, user="UREQUESTER", values=None, label="Approve"):
    return {
        "type": "block_actions", "user": {"id": user}, "team": {"id": "T1"},
        "channel": {"id": "C1"}, "container": {"channel_id": "C1", "message_ts": rec_ts},
        "message": {"ts": rec_ts, "thread_ts": "1699.0001", "blocks": [
            {"type": "actions", "elements": [{"action_id": action_id, "text": {"type": "plain_text", "text": label}}]}]},
        "state": {"values": values or {}},
    }


# --- parse / plan ---------------------------------------------------------------------

def test_parse_messages_accepts_list_dict_string_jsonl(core):
    one = {"version": "1.0", "deleteSurface": {"surfaceId": "x"}}
    assert len(core.parse_messages([one])) == 1
    assert len(core.parse_messages(one)) == 1
    assert len(core.parse_messages(json.dumps([one, one]))) == 2
    assert len(core.parse_messages(json.dumps(one) + "\n" + json.dumps(one))) == 2


@pytest.mark.parametrize("bad,msg", [
    ([], "non-empty"), ([{"version": "1.0"}], "exactly one"),
    ([{"createSurface": {"surfaceId": "a"}, "deleteSurface": {"surfaceId": "a"}}], "exactly one"),
    ([{"createSurface": {}}], "surfaceId"), (["x"], "not an object"),
])
def test_parse_messages_rejects(core, bad, msg):
    with pytest.raises(ValueError, match=msg):
        core.parse_messages(bad)


def test_update_before_create_is_an_integrity_error(core, store):
    plan = core.plan_messages(store, session(core), core.parse_messages(
        [{"version": "1.0", "updateDataModel": {"surfaceId": "nope", "value": 1}}]))
    assert plan.work == {}
    assert plan.errors == [{"version": "1.0", "error": {
        "code": "INTEGRITY_ERROR", "surfaceId": "nope",
        "message": "surface nope does not exist in this conversation; send createSurface first"}}]


def test_create_posts_into_current_thread_and_records_state(core, store):
    slack = FakeSlack()
    results, plan = create(core, store, slack)
    assert plan.notes == [] and plan.errors == []
    kind, channel, thread_ts, text, blocks = slack.calls[0]
    assert (kind, channel, thread_ts) == ("post", "C1", "1699.0001")
    assert text and blocks[0]["type"] == "header"
    assert results == [{"surfaceId": "deploy_approval_42", "op": "posted", "blocks": len(blocks), "buttons": 2, "inputs": 1}]
    key = core.surface_key(session(core).session_key, "deploy_approval_42")
    rec = store.get(key)
    assert rec["ts"] == "1700000000.001" and rec["channel"] == "C1"
    assert rec["authority"] == {"requester_id": "UREQUESTER", "requester_name": "Ada", "chat_type": "group", "approvers": []}
    assert set(rec["buttons"]) == {"a2ui:btn:approve", "a2ui:btn:hold"}


def test_update_components_and_data_model_edit_same_message(core, store):
    slack = FakeSlack()
    create(core, store, slack)
    sess = session(core)
    msgs = core.parse_messages([
        {"version": "1.0", "updateDataModel": {"surfaceId": "deploy_approval_42", "path": "/deploy/version", "value": "v2.14.1"}},
        {"version": "1.0", "updateComponents": {"surfaceId": "deploy_approval_42", "components": [
            {"id": "head", "component": "Text", "text": "# ✅ Approved"}]}},
    ])
    work = core.plan_messages(store, sess, msgs).work
    results = run(core.commit(store, sess, work, slack.ops(core)))
    assert results[0]["op"] == "updated"
    kind, channel, ts, text, blocks = slack.calls[-1]
    assert (kind, ts) == ("update", "1700000000.001")
    assert blocks[0]["text"]["text"] == "✅ Approved" and "v2.14.1" in blocks[1]["text"]["text"]
    assert len([c for c in slack.calls if c[0] == "post"]) == 1


def test_same_surface_id_in_other_thread_is_separate(core, store):
    slack = FakeSlack()
    create(core, store, slack)
    other = session(core, thread_id="1800.0001", session_key="agent:main:slack:group:C1:1800.0001")
    plan = core.plan_messages(store, other, core.parse_messages(
        [{"version": "1.0", "deleteSurface": {"surfaceId": "deploy_approval_42"}},
         {"version": "1.0", "updateDataModel": {"surfaceId": "deploy_approval_42", "value": {}}}]))
    assert plan.work == {} and [e["error"]["code"] for e in plan.errors] == ["INTEGRITY_ERROR"] * 2


def test_delete_strikes_card_and_forgets_it(core, store):
    slack = FakeSlack()
    create(core, store, slack)
    sess = session(core)
    work = core.plan_messages(store, sess, core.parse_messages(
        [{"version": "1.0", "deleteSurface": {"surfaceId": "deploy_approval_42"}}])).work
    results = run(core.commit(store, sess, work, slack.ops(core)))
    assert results == [{"surfaceId": "deploy_approval_42", "op": "deleted"}]
    kind, _, ts, text, blocks = slack.calls[-1]
    assert kind == "update" and blocks[0]["elements"][0]["text"].startswith("🗑️ ~")
    assert store.get(core.surface_key(sess.session_key, "deploy_approval_42")) is None


def test_duplicate_create_is_an_integrity_error(core, store):
    slack = FakeSlack()
    create(core, store, slack)
    results, plan = create(core, store, slack)
    assert results == [] and plan.errors[0]["error"]["code"] == "INTEGRITY_ERROR"
    assert "already exists" in plan.errors[0]["error"]["message"]
    assert [c[0] for c in slack.calls] == ["post"]


def test_delete_then_create_in_one_call_edits_in_place(core, store):
    slack = FakeSlack()
    create(core, store, slack)
    sess = session(core)
    msgs = [{"version": "1.0", "deleteSurface": {"surfaceId": "deploy_approval_42"}}] + example("deploy_approval")
    plan = core.plan_messages(store, sess, core.parse_messages(msgs))
    results = run(core.commit(store, sess, plan.work, slack.ops(core)))
    assert plan.errors == [] and results[0]["op"] == "updated"
    assert [c[0] for c in slack.calls] == ["post", "update"] and slack.calls[1][2] == "1700000000.001"


# --- clicks ---------------------------------------------------------------------------

def _setup_card(core, store, name="deploy_approval"):
    slack = FakeSlack()
    create(core, store, slack, name)
    return slack, "1700000000.001"


def allow_requester(authority, user):
    return None if user == authority.get("requester_id") else f"only {authority.get('requester_id')}"


def test_click_injects_action_with_input_state_and_freezes(core, store):
    slack, ts = _setup_card(core, store)
    injected = []
    body = click_body(ts, "a2ui:btn:approve", values={"a2ui:b:note": {"a2ui:in:note": {"type": "plain_text_input", "value": "ship after 5pm"}}})
    action = {"action_id": "a2ui:btn:approve", "value": '{"c":"approve","p":""}'}
    out = run(core.handle_click(body, action, store=store, slack=slack.ops(core),
                                inject=lambda k, t: injected.append((k, t)) or True, authorize=allow_requester))
    assert out == "injected"
    key, text = injected[0]
    assert key == "agent:main:slack:group:C1:1699.0001"
    first = text.split("\n")[0]
    assert first == '[A2UI action] surface=deploy_approval_42 action=approve context={"releaseId":"rel_42","note":"ship after 5pm"}'
    assert "component=approve by=<@UREQUESTER>" in text and "dataModel=" not in text
    kind, channel, uts, _, blocks = slack.calls[-1]
    assert (kind, uts) == ("update", ts)
    assert not any(b["type"] in ("actions", "input") for b in blocks)
    assert "✅ <@UREQUESTER> → *Approve*" in blocks[-1]["elements"][0]["text"]
    rec = store.find_by_message("C1", ts)[1]
    assert rec["frozen"] is True and rec["dataModel"]["answer"]["note"] == "ship after 5pm"
    # second click while frozen: no second turn
    out2 = run(core.handle_click(body, action, store=store, slack=slack.ops(core),
                                 inject=lambda k, t: injected.append((k, t)) or True, authorize=allow_requester))
    assert out2 == "already_sent" and len(injected) == 1 and slack.calls[-1][0] == "ephemeral"


def test_click_delivers_structured_event_to_an_agent_sink(core, store):
    slack, ts = _setup_card(core, store)

    class Sink:
        undelivered_hint = "(check the queue)"

        def __init__(self):
            self.events = []

        def deliver(self, event):
            self.events.append(event)
            return True

    sink = Sink()
    action = {"action_id": "a2ui:btn:approve", "value": '{"c":"approve","p":""}'}
    out = run(core.handle_click(click_body(ts, "a2ui:btn:approve"), action, store=store, slack=slack.ops(core),
                                inject=sink, authorize=allow_requester))
    assert out == "injected"
    ev = sink.events[0]
    assert ev.kind == "action" and ev.surface_id == "deploy_approval_42" and ev.user_id == "UREQUESTER"
    msg = ev.messages[0]
    assert msg["version"] == "1.0" and msg["action"]["name"] == "approve"
    assert msg["action"]["sourceComponentId"] == "approve" and msg["action"]["context"]["releaseId"] == "rel_42"
    assert ev.text.startswith("[A2UI action] surface=deploy_approval_42")


def test_update_unfreezes(core, store):
    slack, ts = _setup_card(core, store)
    action = {"action_id": "a2ui:btn:hold", "value": '{"c":"hold","p":""}'}
    run(core.handle_click(click_body(ts, "a2ui:btn:hold"), action, store=store, slack=slack.ops(core),
                          inject=lambda k, t: True, authorize=allow_requester))
    sess = session(core)
    work = core.plan_messages(store, sess, core.parse_messages(
        [{"version": "1.0", "updateDataModel": {"surfaceId": "deploy_approval_42", "path": "/answer/note", "value": ""}}])).work
    run(core.commit(store, sess, work, slack.ops(core)))
    assert store.find_by_message("C1", ts)[1]["frozen"] is False


def test_other_user_is_refused_without_injection(core, store):
    slack, ts = _setup_card(core, store)
    injected = []
    out = run(core.handle_click(click_body(ts, "a2ui:btn:approve", user="UOTHER"),
                                {"action_id": "a2ui:btn:approve", "value": '{"c":"approve"}'},
                                store=store, slack=slack.ops(core), inject=lambda k, t: injected.append(t) or True,
                                authorize=allow_requester))
    assert out == "refused" and injected == []
    assert slack.calls[-1] == ("ephemeral", "C1", "UOTHER", "only UREQUESTER")


def test_inject_failure_unfreezes_and_tells_clicker(core, store):
    slack, ts = _setup_card(core, store)
    out = run(core.handle_click(click_body(ts, "a2ui:btn:approve"), {"action_id": "a2ui:btn:approve", "value": '{"c":"approve"}'},
                                store=store, slack=slack.ops(core), inject=lambda k, t: False, authorize=allow_requester))
    assert out == "inject_failed"
    assert store.find_by_message("C1", ts)[1]["frozen"] is False
    assert "Could not deliver this to the agent" in slack.calls[-1][3]


def test_send_data_model_and_form_values(core, store):
    slack, ts = _setup_card(core, store, "dinner_rsvp")
    values = {
        "a2ui:b:name": {"a2ui:in:name": {"type": "plain_text_input", "value": "Ada Lovelace"}},
        "a2ui:b:headcount": {"a2ui:in:headcount": {"type": "number_input", "value": "2"}},
        "a2ui:b:menu": {"a2ui:in:menu": {"type": "radio_buttons", "selected_option": {"value": "japanese"}}},
        "a2ui:b:diet": {"a2ui:in:diet": {"type": "checkboxes", "selected_options": [{"value": "nuts"}]}},
        "a2ui:b:vegan": {"a2ui:in:vegan": {"type": "checkboxes", "selected_options": [{"value": "true"}]}},
    }
    injected = []
    out = run(core.handle_click(click_body(ts, "a2ui:btn:submit", values=values, label="Submit"),
                                {"action_id": "a2ui:btn:submit", "value": '{"c":"submit","p":""}'},
                                store=store, slack=slack.ops(core), inject=lambda k, t: injected.append(t) or True,
                                authorize=allow_requester))
    assert out == "injected"
    lines = injected[0].split("\n")
    ctx = json.loads(lines[0].split("context=", 1)[1])
    assert ctx == {"name": "Ada Lovelace", "guests": 2, "menu": ["japanese"], "diet": ["nuts"], "date": "2026-11-27", "vegan": True}
    model = json.loads(next(l for l in lines if l.startswith("dataModel="))[len("dataModel="):])
    assert model["form"]["name"] == "Ada Lovelace"


def test_unknown_card_and_non_button_actions(core, store):
    slack = FakeSlack()
    out = run(core.handle_click(click_body("9.9", "a2ui:btn:x"), {"action_id": "a2ui:btn:x"}, store=store,
                                slack=slack.ops(core), inject=lambda k, t: True, authorize=allow_requester))
    assert out == "unknown_card" and slack.calls[-1][0] == "ephemeral"
    out = run(core.handle_click(click_body("9.9", "a2ui:in:vegan"), {"action_id": "a2ui:in:vegan"}, store=store,
                                slack=slack.ops(core), inject=lambda k, t: True, authorize=allow_requester))
    assert out == "ignored"
