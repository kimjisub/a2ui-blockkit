"""Targeted repair after Slack refuses blocks (json-pointer in response_metadata), workflow trigger
URL gating, and the retry order in write_card: pointer repair first, conservative render second."""
import asyncio
import json

from a2ui_blockkit import repair
from a2ui_blockkit.lint import lint_blocks

SLACK = "https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json"
IMG = "https://api.slack.com/img/blocks/bkb_template_images/plants.png"
BAD = "https://example.invalid/missing.png"


def surface(*components, data=None, sid="s1"):
    return {"surfaceId": sid, "catalogId": SLACK, "components": list(components), "dataModel": data or {}}


def slack_error(code, *messages):
    err = Exception(code)
    err.response = {"ok": False, "error": code, "response_metadata": {"messages": list(messages)}}
    return err


# --- pointer parsing -----------------------------------------------------------------------

def test_pointer_errors_parse_slack_messages():
    msgs = ["[ERROR] downloading image failed [json-pointer:/blocks/1/rows/1/items/0/block/image_url]",
            "[ERROR] invalid trigger url [json-pointer:/blocks/1/elements/3]",
            "[WARN] something without a pointer",
            "[ERROR] bad [json-pointer:/attachments/0/blocks/0]"]
    assert repair.pointer_errors(msgs) == [
        ("[ERROR] downloading image failed", ["blocks", "1", "rows", "1", "items", "0", "block", "image_url"]),
        ("[ERROR] invalid trigger url", ["blocks", "1", "elements", "3"])]
    # straight from an SDK-style exception, and RFC 6901 escapes
    assert repair.pointer_errors(slack_error("invalid_blocks", "[ERROR] x [json-pointer:/blocks/0/a~1b~0c]")) == [
        ("[ERROR] x", ["blocks", "0", "a/b~c"])]
    assert repair.pointer_errors(Exception("no response")) == []


def test_slack_error_messages_reads_sdk_response_objects():
    class Resp:
        data = {"error": "invalid_blocks", "response_metadata": {"messages": ["[ERROR] m [json-pointer:/blocks/0]"]}}

    err = Exception("invalid_blocks")
    err.response = Resp()
    assert repair.slack_error_messages(err) == ["[ERROR] m [json-pointer:/blocks/0]"]


# --- repairs -----------------------------------------------------------------------------------

LAYOUT = [{"type": "header", "text": {"type": "plain_text", "text": "Hi"}},
          {"type": "layout", "label": "Summary", "rows": [
              {"items": [{"block": {"type": "section", "text": {"type": "mrkdwn", "text": "a"}}}]},
              {"items": [{"block": {"type": "image", "image_url": BAD, "alt_text": "chart"}}]}]}]


def test_image_in_layout_becomes_alt_text_context():
    rep = repair.repair_blocks(LAYOUT, repair.pointer_errors(
        ["[ERROR] downloading image failed [json-pointer:/blocks/1/rows/1/items/0/block/image_url]"]))
    assert rep.complete and rep.urls == {BAD}
    assert rep.blocks[1]["rows"][1]["items"][0]["block"] == {
        "type": "context", "elements": [{"type": "mrkdwn", "text": "🖼 chart"}]}
    assert rep.blocks[0] == LAYOUT[0] and LAYOUT[1]["rows"][1]["items"][0]["block"]["type"] == "image"  # input untouched
    assert "downloading image failed" in rep.notes[0]
    assert lint_blocks(rep.blocks, "message") == []


def test_image_element_accessory_and_card_hero():
    blocks = [{"type": "context", "elements": [{"type": "image", "image_url": BAD, "alt_text": "avatar"},
                                               {"type": "mrkdwn", "text": "hi"}]},
              {"type": "section", "text": {"type": "mrkdwn", "text": "x"},
               "accessory": {"type": "image", "image_url": BAD, "alt_text": "logo"}},
              {"type": "card", "title": {"type": "mrkdwn", "text": "t"},
               "hero_image": {"type": "image", "image_url": BAD, "alt_text": "hero"}},
              {"type": "image", "image_url": BAD, "alt_text": "big"}]
    msgs = ["[ERROR] downloading image failed [json-pointer:/blocks/0/elements/0/image_url]",
            "[ERROR] downloading image failed [json-pointer:/blocks/1/accessory/image_url]",
            "[ERROR] downloading image failed [json-pointer:/blocks/2/hero_image/image_url]",
            "[ERROR] downloading image failed [json-pointer:/blocks/3/image_url]"]
    rep = repair.repair_blocks(blocks, repair.pointer_errors(msgs))
    assert rep.complete and len(rep.notes) == 4
    assert rep.blocks[0]["elements"][0] == {"type": "mrkdwn", "text": "🖼 avatar"}
    assert "accessory" not in rep.blocks[1]
    assert "hero_image" not in rep.blocks[2] and rep.blocks[2]["title"]["text"] == "t"
    assert rep.blocks[3] == {"type": "context", "elements": [{"type": "mrkdwn", "text": "🖼 big"}]}
    assert lint_blocks(rep.blocks, "message") == []


def test_workflow_button_becomes_link_and_rich_text_input_becomes_plain():
    blocks = [{"type": "actions", "elements": [
                  {"type": "button", "text": {"type": "plain_text", "text": "Ok"}, "action_id": "a2ui:btn:ok"},
                  {"type": "workflow_button", "text": {"type": "plain_text", "text": "Run"}, "action_id": "a2ui:wf:wf",
                   "style": "primary", "workflow": {"trigger": {"url": "https://slack.com/shortcuts/Ft0ABCDEF/abcdef0123"}}}]},
              {"type": "input", "block_id": "a2ui:b:rt", "label": {"type": "plain_text", "text": "Body"},
               "element": {"type": "rich_text_input", "action_id": "a2ui:in:rt", "initial_value": {
                   "type": "rich_text", "elements": [{"type": "rich_text_section", "elements": [{"type": "text", "text": "draft"}]}]}}}]
    rep = repair.repair_blocks(blocks, repair.pointer_errors([
        "[ERROR] invalid trigger url [json-pointer:/blocks/0/elements/1]",
        "[ERROR] unsupported element: rich_text_element [json-pointer:/blocks/1/element]"]))
    assert rep.complete and rep.urls == {"https://slack.com/shortcuts/Ft0ABCDEF/abcdef0123"}
    assert rep.blocks[0]["elements"][1] == {"type": "button", "text": {"type": "plain_text", "text": "Run"},
                                            "action_id": "a2ui:wf:wf", "url": "https://slack.com/shortcuts/Ft0ABCDEF/abcdef0123",
                                            "style": "primary"}
    assert rep.blocks[1]["element"] == {"type": "plain_text_input", "multiline": True, "action_id": "a2ui:in:rt",
                                        "initial_value": "draft"}
    assert lint_blocks(rep.blocks, "message") == []


def test_unknown_pointer_is_not_repaired():
    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": "x" * 4000}}]
    assert repair.repair_blocks(blocks, repair.pointer_errors(["[ERROR] too long [json-pointer:/blocks/0/text/text]"])) is None
    assert repair.repair_blocks(blocks, repair.pointer_errors(["[ERROR] gone [json-pointer:/blocks/9]"])) is None
    assert repair.repair_blocks(blocks, []) is None
    mixed = repair.repair_blocks(LAYOUT, repair.pointer_errors([
        "[ERROR] downloading image failed [json-pointer:/blocks/1/rows/1/items/0/block/image_url]",
        "[ERROR] too long [json-pointer:/blocks/0/text/text]"]))
    assert mixed is not None and not mixed.complete and mixed.urls == {BAD}


def test_strip_urls_replaces_known_bad_urls_everywhere():
    blocks, notes = repair.strip_urls(LAYOUT, [BAD])
    assert blocks[1]["rows"][1]["items"][0]["block"]["type"] == "context" and len(notes) == 1
    assert repair.strip_urls(LAYOUT, []) == (LAYOUT, [])
    assert repair.strip_urls(LAYOUT, ["https://other"]) == (LAYOUT, [])


# --- workflow trigger URL gating ---------------------------------------------------------------

def wf(url, **kw):
    return surface({"id": "root", "component": "WorkflowButton", "label": "Run triage", "url": url,
                    "inputs": [{"name": "ticket", "value": "T-9"}], **kw})


def test_workflow_button_only_for_link_trigger_urls(renderer):
    good = renderer.render_surface(wf("https://slack.com/shortcuts/Ft07ABCDEF12/0123456789abcdef0123456789abcdef"))
    el = good.blocks[0]["elements"][0]
    assert el["type"] == "workflow_button" and el["workflow"]["trigger"]["customizable_input_parameters"] == [
        {"name": "ticket", "value": "T-9"}]
    assert good.warnings == [] and lint_blocks(good.blocks, "message") == []

    bad = renderer.render_surface(wf("https://example.com/runbooks/triage", variant="primary"))
    el = bad.blocks[0]["elements"][0]
    assert el == {"type": "button", "text": {"type": "plain_text", "text": "Run triage", "emoji": True},
                  "action_id": el["action_id"], "url": "https://example.com/runbooks/triage", "style": "primary"}
    assert el["action_id"].startswith("a2ui:wf:") and "link button" in bad.warnings[0]
    assert lint_blocks(bad.blocks, "message") == []


def test_safe_render_drops_workflow_buttons(renderer):
    out = renderer.render_surface(wf("https://slack.com/shortcuts/Ft07ABCDEF12/0123456789abcdef0123456789abcdef"), safe=True)
    assert "workflow_button" not in json.dumps(out.blocks)
    assert out.blocks[0]["elements"][0]["type"] == "button" and out.blocks[0]["elements"][0]["url"].startswith("https://slack.com/")


def test_lint_flags_bad_trigger_urls():
    el = {"type": "workflow_button", "text": {"type": "plain_text", "text": "Run"}, "action_id": "a",
          "workflow": {"trigger": {"url": "https://example.com/x"}}}
    assert any("not a Workflow Builder link trigger" in p for p in lint_blocks([{"type": "actions", "elements": [el]}]))


# --- write_card retry order --------------------------------------------------------------------

class Slack:
    """Rejects posts carrying *bad* (a URL) with Slack's pointer to it; *always* rejects everything."""

    def __init__(self, bad=BAD, always=False, pointer_ok=True):
        self.calls, self.bad, self.always, self.pointer_ok = [], bad, always, pointer_ok

    async def post(self, **kw):
        return self._send("post", kw)

    async def update(self, **kw):
        return self._send("update", kw)

    def _send(self, op, kw):
        self.calls.append((op, kw))
        if self.always or self.bad in json.dumps(kw["blocks"]):
            msg = "[ERROR] downloading image failed [json-pointer:/blocks/1/rows/0/items/1/block/image_url]"
            raise slack_error("invalid_blocks", *([msg] if self.pointer_ok else []))
        return {"ts": "9.1", "channel": kw["channel"]} if op == "post" else {}

    def ops(self, core):
        return core.SlackOps(post=self.post, update=self.update, ephemeral=self.update)


def layout_surface(url=BAD):
    return surface({"id": "root", "component": "Column", "children": ["t", "lay"]},
                   {"id": "t", "component": "Text", "text": "Status"},
                   {"id": "lay", "component": "Layout", "label": "Summary", "rows": [{"items": ["a", "img"]}]},
                   {"id": "a", "component": "Text", "text": "*Status*\nGreen"},
                   {"id": "img", "component": "Image", "url": url, "description": "chart"})


def commit(core, tmp_path, slack, surf):
    store = core.SurfaceStore(tmp_path / "s.json")
    sess = core.Session("slack", "C1", "1.0", "sk", "U1", "Ada")
    plan = core.plan_messages(store, sess, core.parse_messages([{"version": "1.0", "createSurface": surf}]))
    results = asyncio.run(core.commit(store, sess, plan.work, slack.ops(core)))
    return store, results


def test_pointer_repair_retries_once_before_conservative_mode(core, tmp_path):
    slack = Slack()
    store, results = commit(core, tmp_path, slack, layout_surface())
    first, second = slack.calls
    assert first[1]["blocks"][1]["type"] == "layout" and BAD in json.dumps(first[1]["blocks"])
    assert second[1]["blocks"][1]["type"] == "layout"   # same rich card, only the image replaced
    assert second[1]["blocks"][1]["rows"][0]["items"][1]["block"] == {
        "type": "context", "elements": [{"type": "mrkdwn", "text": "🖼 chart"}]}
    assert results[0]["op"] == "posted" and any("could not be loaded" in w for w in results[0]["warnings"])
    rec = store.find_by_message("C1", "9.1")[1]
    assert not rec.get("safe") and rec["blocked_urls"] == [BAD]
    # later edits strip the refused URL up front: one call, no rejection
    n = len(slack.calls)
    asyncio.run(core.refresh(store, core.surface_key("sk", "s1"), rec, slack.ops(core)))
    assert len(slack.calls) == n + 1 and slack.calls[-1][0] == "update" and BAD not in json.dumps(slack.calls[-1][1])


def test_failed_pointer_retry_falls_back_to_conservative(core, tmp_path):
    slack = Slack(always=True)
    import pytest
    with pytest.raises(Exception):
        commit(core, tmp_path, slack, layout_surface())
    # original, pointer-repaired, conservative: then the error surfaces
    assert len(slack.calls) == 3
    assert slack.calls[1][1]["blocks"][1]["type"] == "layout"
    assert all(b["type"] != "layout" for b in slack.calls[2][1]["blocks"])
    assert BAD not in json.dumps(slack.calls[2][1]["blocks"])   # the refused URL stays out of the safe render too


def test_no_pointer_goes_straight_to_conservative(core, tmp_path):
    slack = Slack(bad='"layout"', pointer_ok=False)
    store, results = commit(core, tmp_path, slack, layout_surface())
    assert len(slack.calls) == 2 and all(b["type"] != "layout" for b in slack.calls[1][1]["blocks"])
    assert any("conservative" in w for w in results[0]["warnings"])
    assert store.find_by_message("C1", "9.1")[1]["safe"] is True
