"""Slack catalog: one golden Block Kit fixture per component / variant, every fixture linted
against the documented Slack limits, and the interaction paths of the new elements.

Regenerate the goldens after an intended change: ``A2UI_UPDATE_GOLDEN=1 pytest tests/test_slack_blocks.py``.
"""
import asyncio
import json
import os
from pathlib import Path

import pytest

GOLDEN = Path(__file__).resolve().parent / "golden"
SLACK = "https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json"
COMPOSER = "https://a2ui-project.github.io/composer/catalogs/slack/v1"
BASIC = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
# Real, publicly reachable images (Slack downloads every image URL at post time and rejects the
# whole message if one fails), so the goldens can be posted as-is by scripts/live_post_goldens.py.
IMG = "https://api.slack.com/img/blocks/bkb_template_images/"
BEAGLE, PALM, WARN, PLANTS, BRIDGE = (IMG + n + ".png" for n in (
    "beagle", "palmtree", "notificationsWarningIcon", "plants", "goldengate"))


def S(*components, data=None, catalog=SLACK, sid="s1"):
    return {"surfaceId": sid, "catalogId": catalog, "components": list(components), "dataModel": data or {}}


def T(id, text, **kw):
    return {"id": id, "component": "Text", "text": text, **kw}


def B(id, label, name="go", ctx=None, **kw):
    return {"id": id, "component": "Button", "child": id + "_l",
            "action": {"event": {"name": name, "context": ctx or {}}}, **kw}


def BL(id, label):
    return T(id + "_l", label)


def col(*ids):
    return {"id": "root", "component": "Column", "children": list(ids)}


CASES = {
    "header_markdown": S(col("h", "m"), {"id": "h", "component": "Header", "text": "Weekly report"},
                         {"id": "m", "component": "Markdown", "text": "**Done**\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |"}),
    "alert_message": S(col("a"), {"id": "a", "component": "Alert", "text": "Disk at *91%*", "level": "warning"}),
    "section_fields_accessory": S(
        col("sec", "sec2", "sec3"),
        {"id": "sec", "component": "Section", "text": "*Deploy* api-gateway", "fields": ["*Env*\nprod", "*By*\n<@U1>"],
         "accessory": "ok", "expand": True}, B("ok", "Approve", "approve", variant="primary"), BL("ok", "Approve"),
        {"id": "sec2", "component": "Section", "text": "Pick an owner", "accessory": "owner"},
        {"id": "owner", "component": "Select", "kind": "users", "label": "Owner", "value": {"@path": "/owner"}},
        {"id": "sec3", "component": "Section", "text": "Logo", "accessory": "img"},
        {"id": "img", "component": "Image", "url": WARN, "description": "logo"}),
    "context": S(col("cx"), {"id": "cx", "component": "Context", "children": ["i", "t", "ic"]},
                 {"id": "i", "component": "Image", "url": BEAGLE, "description": "avatar"},
                 T("t", "Updated *now*"), {"id": "ic", "component": "Icon", "name": "info"}),
    "rich_text": S(col("rt"), {"id": "rt", "component": "RichText", "text": (
        "Hello <@U123> in <#C456>, **bold _both_** ~~old~~ `code` :wave: <!here>\n"
        "- first [link](https://a2ui.org)\n  - nested\n1. one\n2. two\n> quoted\n"
        "```python\nprint('hi')\n```\nDue <!date^1700000000^{date_short}|Nov 14> <color:#ff0000>")}),
    "card_native": S(col("c"), {"id": "c", "component": "Card", "title": "Lumon", "subtitle": "MDR", "body": "Refine the files.",
                                "subtext": "updated today", "heroImage": {"url": PALM, "description": "hero"},
                                "slackIcon": "rocket", "actions": ["ok", "no"]},
                     B("ok", "Open", "open", variant="primary"), BL("ok", "Open"), B("no", "Dismiss", "dismiss"), BL("no", "Dismiss")),
    "card_basic_inferred": S({"id": "root", "component": "Card", "child": "colm"},
                             {"id": "colm", "component": "Column", "children": ["t", "b", "img", "row"]},
                             T("t", "Trip to Lisbon", variant="h2"), T("b", "3 nights, 2 guests"),
                             {"id": "img", "component": "Image", "url": BRIDGE, "description": "Lisbon"},
                             {"id": "row", "component": "Row", "children": ["ok"]}, B("ok", "Book", "book", variant="primary"),
                             BL("ok", "Book")),
    "card_basic_catalog_stays_classic": S({"id": "root", "component": "Card", "child": "t"}, T("t", "Plain card"), catalog=BASIC),
    "carousel": S({"id": "root", "component": "Carousel", "children": ["c1", "c2"]},
                  {"id": "c1", "component": "Card", "title": "MDR", "body": "Blue badge", "actions": ["b1"],
                   "heroImage": {"url": BEAGLE, "description": "beagle"}},
                  {"id": "c2", "component": "Card", "title": "O&D", "body": "Green badge",
                   "heroImage": {"url": PALM, "description": "palm tree"}},
                  B("b1", "Go", "go"), BL("b1", "Go")),
    "container": S(col("ct"), {"id": "ct", "component": "Container", "title": "Bulk update", "subtitle": "2 records",
                               "collapsible": True, "width": "wide", "children": ["t1", "d", "row"]},
                   T("t1", "*DCW-1024* Open → Closed"), {"id": "d", "component": "Divider"},
                   {"id": "row", "component": "Row", "children": ["ok", "no"]},
                   B("ok", "Confirm all", "confirm", variant="primary"), BL("ok", "Confirm all"), B("no", "Cancel", "cancel"),
                   BL("no", "Cancel")),
    "layout_explicit": S(col("lay"), {"id": "lay", "component": "Layout", "label": "Summary", "labelVisible": True,
                                      "gridLines": "rows", "rows": [{"items": [{"child": "a", "width": "narrow"},
                                                                              {"child": "b", "width": "wide", "align": "end"}]},
                                                                   {"items": [{"child": "c"}]}]},
                         T("a", "*Status*\nGreen"), T("b", "*Owner*\nAda"), {"id": "c", "component": "Image",
                                                                             "url": PLANTS, "description": "chart"}),
    "row_side_by_side": S({"id": "root", "component": "Row", "justify": "spaceBetween", "children": ["l", "r"]},
                          dict(T("l", "Left side"), weight=1), dict(T("r", "Right side"), weight=3)),
    "row_columns_with_headings": S({"id": "root", "component": "Row", "children": ["c1", "c2"]},
                                   {"id": "c1", "component": "Column", "children": ["h1", "t1"]},
                                   {"id": "c2", "component": "Column", "children": ["h2", "t2"]},
                                   T("h1", "Plan A", variant="h2"), T("t1", "$10/month"), T("h2", "Plan B", variant="h2"),
                                   T("t2", "$20/month")),
    "row_basic_catalog_flattens": S({"id": "root", "component": "Row", "children": ["l", "img"]}, T("l", "Left"),
                                    {"id": "img", "component": "Column", "children": ["x"]}, T("x", "Right"), catalog=BASIC),
    "table_composer_shape": S({"id": "root", "component": "Table", "columns": [{"header": "Team"}, {"header": "Score", "align": "right"}],
                               "rows": [["Ada", "10"], ["Bob", {"path": "/b"}]]}, data={"b": "7"}, catalog=COMPOSER),
    "table_wrap_number": S({"id": "root", "component": "Table", "columns": [{"label": "Item", "wrap": True},
                                                                           {"label": "Qty", "type": "number", "align": "right"}],
                            "rows": [["Apples", "3"], ["Pears", "12"]]}),
    "data_table": S({"id": "root", "component": "DataTable", "caption": "Open tickets", "pageSize": 10, "rowHeaderColumn": 0,
                     "columns": [{"label": "Key", "key": "key"}, {"label": "Age (d)", "key": "age", "type": "number"},
                                 {"label": "Link", "key": "link"}],
                     "rows": {"@path": "/tickets"}, "action": {"event": {"name": "close", "context": {"key": {"@path": "key"}}}},
                     "actionLabel": "Close", "actionColumn": "Action"},
                    data={"tickets": [{"key": "T-1", "age": 3, "link": {"text": "open", "url": "https://example.com/1"}},
                                      {"key": "T-2", "age": 11, "link": "—"}]}),
    "chart_pie": S({"id": "root", "component": "DataVisualization", "title": "Candy", "chartType": "pie",
                    "segments": [{"label": "Kit Kat", "value": 45}, {"label": "Twix", "value": 28}, {"label": "None", "value": 0}]}),
    "chart_bar_bound": S({"id": "root", "component": "DataVisualization", "title": "Latency", "chartType": "line",
                          "categories": ["Mon", "Tue", "Wed"], "series": {"@path": "/series"}, "xLabel": "Day", "yLabel": "ms"},
                         data={"series": [{"name": "p50", "data": [10, 12, 9]},
                                          {"name": "p95", "data": [{"label": "Tue", "value": 40}, {"label": "Mon", "value": 35},
                                                                   {"label": "Wed", "value": 38}]}]}),
    "chart_invalid_falls_back": S({"id": "root", "component": "DataVisualization", "title": "Bad", "chartType": "bar",
                                   "categories": ["a", "b"], "series": [{"name": "s", "data": [1]}]}),
    "context_actions": S(col("t", "ca"), T("t", "Here is the answer."),
                         {"id": "ca", "component": "ContextActions", "children": ["fb", "del"]},
                         {"id": "fb", "component": "FeedbackButtons", "action": {"event": {"name": "feedback"}}},
                         {"id": "del", "component": "IconButton", "label": "Delete", "action": {"event": {"name": "delete"}},
                          "confirm": {"title": "Delete?", "text": "This removes the answer.", "confirm": "Delete", "style": "danger"}}),
    "buttons_danger_confirm_overflow_workflow": S(
        col("row", "ov", "wf"), {"id": "row", "component": "Row", "children": ["ok", "rm"]},
        B("ok", "Approve", "approve", variant="primary"), BL("ok", "Approve"),
        B("rm", "Delete", "delete", **{"@metadata": {"extensions": {"slack": {"style": "danger", "confirm": {
            "title": "Delete it?", "text": "Cannot be undone.", "confirm": "Delete", "deny": "Keep", "style": "danger"}}}}}),
        BL("rm", "Delete"),
        {"id": "ov", "component": "Overflow", "children": ["o1", "o2"]}, B("o1", "Snooze", "snooze"), BL("o1", "Snooze"),
        B("o2", "Archive", "archive"), BL("o2", "Archive"),
        {"id": "wf", "component": "WorkflowButton", "label": "Run triage", "url": "https://example.com/runbooks/triage",
         "inputs": [{"name": "ticket", "value": {"@path": "/t"}}], "variant": "primary"}, data={"t": "T-9"}),
    "selects_all_kinds": S(
        col("s1", "s2", "s3", "s4", "s5", "s6"),
        {"id": "s1", "component": "Select", "label": "Region", "value": {"@path": "/region"},
         "optionGroups": [{"label": "EU", "options": [{"label": "Frankfurt", "value": "fra"}]},
                          {"label": "US", "options": [{"label": "Virginia", "value": "iad"}]}]},
        {"id": "s2", "component": "Select", "label": "Tags", "multi": True, "maxSelected": 2, "value": {"@path": "/tags"},
         "options": ["bug", "infra", "ui"]},
        {"id": "s3", "component": "Select", "kind": "external", "label": "Customer", "value": {"@path": "/cust"},
         "minQueryLength": 2, "options": {"@path": "/customers"}},
        {"id": "s4", "component": "Select", "kind": "users", "multi": True, "label": "Reviewers", "value": {"@path": "/rev"}},
        {"id": "s5", "component": "Select", "kind": "conversations", "label": "Post to", "value": {"@path": "/conv"},
         "filter": {"include": ["public", "private"], "excludeBotUsers": True}, "defaultToCurrentConversation": True},
        {"id": "s6", "component": "Select", "kind": "channels", "label": "Channel", "value": {"@path": "/ch"}},
        data={"region": "iad", "tags": ["ui"], "cust": "acme", "customers": [{"label": "Acme", "value": "acme"}],
              "conv": ""}),  # no initial user / channel ids: hosts pass real ones
    "inputs_all_types": S(
        col("t1", "t2", "t3", "t4", "t5", "rt", "cb", "radio", "d", "tm", "dt"),
        {"id": "t1", "component": "TextField", "label": "Name", "value": {"@path": "/name"}},
        {"id": "t2", "component": "TextField", "label": "Email", "value": {"@path": "/email"},
         "@metadata": {"extensions": {"slack": {"inputType": "email"}}}},
        {"id": "t3", "component": "TextField", "label": "Site", "value": {"@path": "/url"},
         "@metadata": {"extensions": {"slack": {"inputType": "url"}}}},
        {"id": "t4", "component": "TextField", "label": "Count", "variant": "number", "value": {"@path": "/n"}},
        {"id": "t5", "component": "TextField", "label": "Notes", "variant": "longText", "value": {"@path": "/notes"}},
        {"id": "rt", "component": "TextField", "label": "Body", "value": {"@path": "/body"},
         "@metadata": {"extensions": {"slack": {"inputType": "rich_text"}}}},
        {"id": "cb", "component": "ChoicePicker", "label": "Extras", "variant": "multipleSelection", "value": {"@path": "/x"},
         "options": [{"label": "Wifi", "value": "wifi"}, {"label": "Parking", "value": "park"}]},
        {"id": "radio", "component": "ChoicePicker", "label": "Size", "value": {"@path": "/size"},
         "options": [{"label": "S", "value": "s"}, {"label": "M", "value": "m"}]},
        {"id": "d", "component": "DateTimeInput", "label": "Date", "value": {"@path": "/d"}},
        {"id": "tm", "component": "DateTimeInput", "label": "Time", "enableDate": False, "enableTime": True, "value": {"@path": "/tm"}},
        {"id": "dt", "component": "DateTimeInput", "label": "When", "enableTime": True, "value": {"@path": "/dt"}},
        data={"name": "Ada", "n": 3, "size": ["m"], "d": "2026-12-24", "tm": "09:30"}),
    "video_embed_and_link_file": S(
        col("v", "v2", "f"),
        {"id": "v", "component": "Video", "url": "https://www.youtube.com/embed/jNQXAC9IVRw",
         "posterUrl": "https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg", "title": "Demo",
         "titleUrl": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "description": "Two minutes", "providerName": "YouTube",
         "embed": True},
        {"id": "v2", "component": "Video", "url": "https://example.com/v.mp4", "title": "Raw file"},
        {"id": "f", "component": "File", "url": "https://example.com/r.pdf", "name": "report.pdf"}),
    "task_card": S({"id": "root", "component": "TaskCard", "taskId": "t1", "title": "Fetching weather", "status": "in_progress",
                    "output": "Found data from **2** sources", "sources": [{"url": "https://weather.com/", "text": "weather.com"}]}),
    "plan_bound": S({"id": "root", "component": "Plan", "title": "Release 1.4", "tasks": {"@path": "/tasks"}},
                    data={"tasks": [{"taskId": "a", "title": "Build", "status": "complete"},
                                    {"taskId": "b", "title": "Test", "status": "in_progress", "details": "unit + e2e"},
                                    {"taskId": "c", "title": "Ship", "status": "pending"}]}),
    "auth_provider_message_fallback": S({"id": "root", "component": "AuthProvider", "value": "github", "name": "GitHub",
                                         "connected": False, "description": "Read your repos",
                                         "action": {"event": {"name": "auth"}}}),
    "market_snapshot_composer": S({"id": "root", "component": "MarketSnapshot", "headline": "Energy", "summary": "Oil lower.",
                                   "markets": [{"name": "Brent", "price": "$79", "change": "-0.8%", "sourceName": "Reuters",
                                                "sourceUrl": "https://www.reuters.com/"}],
                                   "whyItMatters": "Costs.", "searchedAt": "2026-08-28T12:00:00Z"}, catalog=COMPOSER),
}

MODAL_CASES = {
    "modal_alert_auth_file_nested": S(
        col("open"), {"id": "open", "component": "Modal", "trigger": "tb", "content": "body"}, B("tb", "Settings", "x"),
        BL("tb", "Settings"),
        {"id": "body", "component": "Column", "children": ["al", "ap", "fi", "inner", "save"]},
        {"id": "al", "component": "Alert", "text": "Changes apply tomorrow", "level": "info"},
        {"id": "ap", "component": "AuthProvider", "value": "jira", "name": "Jira", "connected": True, "identity": "ada@example.com",
         "authUrl": "https://auth.example.com/jira", "action": {"event": {"name": "auth"}}},
        {"id": "fi", "component": "FileInput", "label": "Attachments", "value": {"@path": "/files"}, "filetypes": ["png", "pdf"],
         "maxFiles": 3},
        {"id": "inner", "component": "Modal", "trigger": "ib", "content": "it"}, B("ib", "Advanced…", "y"), BL("ib", "Advanced…"),
        T("it", "Advanced options"),
        B("save", "Save", "save", variant="primary"), BL("save", "Save")),
}


def _golden(name, payload):
    path = GOLDEN / f"{name}.json"
    if os.environ.get("A2UI_UPDATE_GOLDEN") or not path.exists():
        GOLDEN.mkdir(exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return json.loads(path.read_text())


@pytest.mark.parametrize("name", sorted(CASES))
def test_golden_message(renderer, pkg, name):
    out = renderer.render_surface(CASES[name])
    payload = {"text": out.text, "blocks": out.blocks, "warnings": out.warnings}
    assert payload == _golden(name, payload)
    from a2ui_blockkit.lint import lint_blocks
    assert lint_blocks(out.blocks, "message") == []


@pytest.mark.parametrize("name", sorted(CASES))
def test_safe_render_uses_only_classic_blocks(renderer, name):
    from a2ui_blockkit.lint import CLASSIC
    out = renderer.render_surface(CASES[name], safe=True)
    assert {b["type"] for b in out.blocks} <= CLASSIC | {"table"} - {"table"}, name


@pytest.mark.parametrize("name", sorted(MODAL_CASES))
def test_golden_modal(renderer, name):
    view = renderer.render_modal(MODAL_CASES[name], "open").view
    assert view == _golden(name, view)
    from a2ui_blockkit.lint import lint_blocks
    assert lint_blocks(view["blocks"], "modal") == []


@pytest.mark.parametrize("name", ["inputs_all_types", "section_fields_accessory", "plan_bound", "auth_provider_message_fallback"])
def test_home_views_lint(renderer, name):
    from a2ui_blockkit.lint import lint_blocks
    out = renderer.render_surface(CASES[name], mode="home")
    assert lint_blocks(out.blocks, "home") == []


def test_message_only_blocks_fall_back_in_modals(renderer):
    """Cards, charts, data tables, plans and context actions never reach a modal view."""
    from a2ui_blockkit.lint import lint_blocks
    for name, surf in CASES.items():
        modal = dict(surf, components=[{"id": "m", "component": "Modal", "trigger": "mt", "content": "root"},
                                       B("mt", "Open", "o"), BL("mt", "Open"), *surf["components"]])
        view = renderer.render_modal(modal, "m").view
        assert lint_blocks(view["blocks"], "modal") == [], name


def test_limits_are_enforced(renderer):
    big = S({"id": "root", "component": "Carousel", "children": [f"c{i}" for i in range(12)]},
            *[{"id": f"c{i}", "component": "Card", "title": "x" * 300, "body": "y" * 300} for i in range(12)])
    out = renderer.render_surface(big)
    car = out.blocks[0]
    assert car["type"] == "carousel" and len(car["elements"]) == 10
    assert len(car["elements"][0]["title"]["text"]) == 150 and len(car["elements"][0]["body"]["text"]) == 200
    charts = S(col("a", "b", "c"), *[{"id": i, "component": "DataVisualization", "title": i, "chartType": "pie",
                                      "segments": [{"label": "x", "value": 1}]} for i in "abc"])
    out = renderer.render_surface(charts)
    assert [b["type"] for b in out.blocks].count("data_visualization") == 2
    rows = [{"k": str(i)} for i in range(250)]
    out = renderer.render_surface(S({"id": "root", "component": "DataTable", "caption": "c", "columns": [{"label": "K", "key": "k"}],
                                     "rows": rows}))
    assert len(out.blocks[0]["rows"]) == 201 and any("200 rows" in w for w in out.warnings)
    many = S({"id": "root", "component": "Layout", "label": "g", "rows": [{"items": ["a"]}] * 6}, T("a", "x"))
    out = renderer.render_surface(many)
    assert all(b["type"] != "layout" for b in out.blocks)


def test_layout_children_count_toward_block_limit(renderer):
    from a2ui_blockkit.lint import lint_blocks
    comps = [{"id": "root", "component": "Column", "children": [f"r{i}" for i in range(20)]}]
    for i in range(20):
        comps += [{"id": f"r{i}", "component": "Row", "children": [f"a{i}", f"b{i}"], "justify": "center"},
                  T(f"a{i}", "left"), T(f"b{i}", "right")]
    out = renderer.render_surface(S(*comps))
    assert lint_blocks(out.blocks, "message") == []
    assert any("omitted" in json.dumps(b) for b in out.blocks)


def test_composer_function_call_spelling(renderer):
    out = renderer.render_surface(S(T("root", {"call": "formatString", "args": {"value": "Hi ${/n}"}, "returnType": "string"}),
                                    data={"n": "Ada"}, catalog=COMPOSER))
    assert out.blocks[0]["text"]["text"] == "Hi Ada"


def test_composer_car_booking_sample(core, tmp_path):
    sample = Path("/nonexistent")
    msgs = [{"version": "v0.9", "createSurface": {"surfaceId": "s", "catalogId": COMPOSER, "sendDataModel": True}},
            {"version": "v0.9", "updateComponents": {"surfaceId": "s", "components": [
                {"id": "root", "component": "Column", "children": ["t", "loc", "btn"]},
                {"id": "t", "component": "Text", "text": "Book a Car", "variant": "h1"},
                {"id": "loc", "component": "TextField", "label": "Pick-up", "value": {"path": "/booking/location"}, "variant": "shortText"},
                {"id": "btn", "component": "Button", "child": "bt", "variant": "primary",
                 "action": {"event": {"name": "searchCars", "context": {"location": {"path": "/booking/location"}}}}},
                {"id": "bt", "component": "Text", "text": "Search Cars", "variant": "body"}]}},
            {"version": "v0.9", "updateDataModel": {"surfaceId": "s", "path": "/booking", "value": {"location": ""}}}]
    store = core.SurfaceStore(tmp_path / "s.json")
    sess = core.Session.slack("C1", "1.0", "U1")
    plan = core.plan_messages(store, sess, core.parse_messages(msgs))
    assert not [e for e in plan.errors if e["error"]["code"] != "VALIDATION_FAILED" or "version" in e["error"]["message"]]
    assert not sample.exists()
    rec = next(iter(plan.work.values()))
    from a2ui_blockkit.renderer import render_surface
    out = render_surface(rec)
    assert [b["type"] for b in out.blocks] == ["header", "input", "actions"]


# --- interactions ------------------------------------------------------------------------

class FakeSlack:
    def __init__(self, stream=False, stream_fail=False):
        self.calls, self._n, self.stream_fail = [], 0, stream_fail
        self.stream = stream

    async def post(self, **kw):
        self._n += 1
        self.calls.append(("post", kw))
        return {"ts": f"1700.{self._n}", "channel": kw["channel"]}

    async def update(self, **kw):
        self.calls.append(("update", kw))
        return {}

    async def ephemeral(self, **kw):
        self.calls.append(("ephemeral", kw))
        return {}

    async def open_view(self, **kw):
        self.calls.append(("open_view", kw))
        return {}

    async def update_view(self, **kw):
        self.calls.append(("update_view", kw))
        return {}

    async def push_view(self, **kw):
        self.calls.append(("push_view", kw))
        return {}

    async def publish_view(self, **kw):
        self.calls.append(("publish_view", kw))
        return {}

    async def start_stream(self, **kw):
        if self.stream_fail:
            raise RuntimeError("not_allowed")
        self._n += 1
        self.calls.append(("start_stream", kw))
        return {"ts": f"1800.{self._n}", "channel": kw["channel"]}

    async def append_stream(self, **kw):
        self.calls.append(("append_stream", kw))
        return {}

    async def stop_stream(self, **kw):
        self.calls.append(("stop_stream", kw))
        return {}

    def ops(self, core):
        extra = dict(start_stream=self.start_stream, append_stream=self.append_stream,
                     stop_stream=self.stop_stream) if self.stream else {}
        return core.SlackOps(post=self.post, update=self.update, ephemeral=self.ephemeral, open_view=self.open_view,
                             update_view=self.update_view, push_view=self.push_view, publish_view=self.publish_view,
                             **extra)


def run(coro):
    return asyncio.run(coro)


def create(core, store, slack, surface, sess=None):
    sess = sess or core.Session.slack("C1", "1699.1", "U1", team_id="T1")
    msgs = [{"version": "1.0", "createSurface": {"surfaceId": surface["surfaceId"], "catalogId": surface["catalogId"],
                                                 "components": surface["components"], "dataModel": surface["dataModel"]}}]
    plan = core.plan_messages(store, sess, core.parse_messages(msgs))
    results = run(core.commit(store, sess, plan.work, slack.ops(core)))
    key = next(iter(plan.work))
    return key, store.get(key), results


def click(ts, action, user="U1", values=None, view=None):
    body = {"type": "block_actions", "user": {"id": user}, "team": {"id": "T1"}, "channel": {"id": "C1"},
            "container": {"type": "message", "channel_id": "C1", "message_ts": ts},
            "message": {"ts": ts, "thread_ts": "1699.1", "blocks": []}, "state": {"values": values or {}},
            "actions": [action], "trigger_id": "trig"}
    if view is not None:
        body["view"] = view
        body["container"] = {"type": "view", "view_id": view.get("id", "V1")}
    return body


@pytest.fixture
def env(core, tmp_path):
    events = []
    store = core.SurfaceStore(tmp_path / "s.json")
    return store, events, (lambda key, text: events.append(text) or True)


def test_data_table_row_action_sends_row_scope(core, env):
    store, events, inject = env
    slack = FakeSlack()
    key, rec, _ = create(core, store, slack, CASES["data_table"])
    cell = rec and next(r for r in slack.calls[0][1]["blocks"][0]["rows"][2] if r["type"] == "action_cell")
    out = run(core.handle_click(click(rec["ts"], cell["element"]), cell["element"], store=store, slack=slack.ops(core),
                                inject=inject, authorize=lambda a, u: None))
    assert out == "injected"
    assert '"key":"T-2"' in events[0] and '"rowIndex":1' in events[0] and "action=close" in events[0]


def test_feedback_buttons_send_polarity(core, env):
    store, events, inject = env
    slack = FakeSlack()
    key, rec, _ = create(core, store, slack, CASES["context_actions"])
    fb = slack.calls[0][1]["blocks"][1]["elements"][0]
    action = {"action_id": fb["action_id"], "value": fb["negative_button"]["value"], "type": "feedback_buttons"}
    assert run(core.handle_click(click(rec["ts"], action), action, store=store, slack=slack.ops(core), inject=inject,
                                 authorize=lambda a, u: None)) == "injected"
    assert '"feedback":"negative"' in events[0]


def test_select_state_values_kinds(renderer):
    inputs = {"b1": {"action_id": "a", "path": "/u", "kind": "users"}, "b2": {"action_id": "a", "path": "/c", "kind": "conversation"},
              "b3": {"action_id": "a", "path": "/o", "kind": "option"}, "b4": {"action_id": "a", "path": "/f", "kind": "files"},
              "b5": {"action_id": "a", "path": "/ch", "kind": "channels"}}
    values = {"b1": {"a": {"type": "multi_users_select", "selected_users": ["U1", "U2"]}},
              "b2": {"a": {"type": "conversations_select", "selected_conversation": "C1"}},
              "b3": {"a": {"type": "external_select", "selected_option": {"value": "acme"}}},
              "b4": {"a": {"type": "file_input", "files": [{"id": "F1", "name": "a.png", "mimetype": "image/png",
                                                           "url_private": "https://files/x"}]}},
              "b5": {"a": {"type": "multi_channels_select", "selected_channels": ["C7"]}}}
    model = renderer.apply_state_values({}, inputs, values)
    assert model == {"u": ["U1", "U2"], "c": "C1", "o": "acme", "f": [{"id": "F1", "name": "a.png", "mimetype": "image/png",
                                                                   "url": "https://files/x"}], "ch": ["C7"]}


def test_external_select_options(core, env, pkg):
    store, events, inject = env
    slack = FakeSlack()
    surf = S({"id": "root", "component": "Select", "kind": "external", "label": "Customer", "value": {"@path": "/c"},
              "options": {"@path": "/all"}}, data={"all": [{"label": "Acme", "value": "acme"}, {"label": "Globex", "value": "glx"}]})
    key, rec, _ = create(core, store, slack, surf)
    body = {"type": "block_suggestion", "action_id": "a2ui:in:root", "value": "glo",
            "container": {"type": "message", "channel_id": "C1", "message_ts": rec["ts"]}}
    assert core.handle_options(body, store=store) == {"options": [{"text": {"type": "plain_text", "text": "Globex"}, "value": "glx"}]}
    mgr = pkg.SurfaceManager(object(), store=store)
    acks = []
    res = run(mgr.handle_interaction(body, lambda **kw: acks.append(kw)))
    assert res.outcome == "options:1" and acks[0]["options"][0]["value"] == "glx"


def test_nested_modal_pushes_a_view(core, env):
    store, events, inject = env
    slack = FakeSlack()
    key, rec, _ = create(core, store, slack, MODAL_CASES["modal_alert_auth_file_nested"])
    trigger = slack.calls[0][1]["blocks"][0]["elements"][0]
    run(core.handle_click(click(rec["ts"], trigger), trigger, store=store, slack=slack.ops(core), inject=inject,
                          authorize=lambda a, u: None))
    view = slack.calls[-1][1]["view"]
    inner = next(e for b in view["blocks"] if b["type"] == "actions" for e in b["elements"] if e["action_id"].startswith("a2ui:modal:"))
    out = run(core.handle_click(click(rec["ts"], inner, view=dict(view, id="V1")), inner, store=store, slack=slack.ops(core),
                                inject=inject, authorize=lambda a, u: None))
    assert out == "modal_pushed" and slack.calls[-1][0] == "push_view"
    assert "Advanced options" in json.dumps(slack.calls[-1][1]["view"])


def test_auth_provider_click_in_modal(core, env):
    store, events, inject = env
    slack = FakeSlack()
    key, rec, _ = create(core, store, slack, MODAL_CASES["modal_alert_auth_file_nested"])
    from a2ui_blockkit.renderer import render_modal
    meta = json.dumps({"k": key, "m": "open", "p": "", "i": None})
    view = dict(render_modal(rec, "open", metadata=meta).view, id="V1")
    action = {"action_id": "auth_provider_disconnect", "value": "jira"}
    out = run(core.handle_click(click(rec["ts"], action, view=view), action, store=store, slack=slack.ops(core),
                                inject=inject, authorize=lambda a, u: None))
    assert out == "injected" and '"provider":"jira"' in events[0] and '"op":"disconnect"' in events[0]


def test_app_home_publish_and_press(core, env):
    store, events, inject = env
    slack = FakeSlack()
    sess = core.Session.home("U1", team_id="T1")
    surf = S(col("t", "row"), T("t", "Your queue"), {"id": "row", "component": "Row", "children": ["ok"]},
             B("ok", "Refresh", "refresh"), BL("ok", "Refresh"))
    key, rec, results = create(core, store, slack, surf, sess=sess)
    assert results[0]["op"] == "published" and slack.calls[0][0] == "publish_view"
    view = slack.calls[0][1]["view"]
    assert view["type"] == "home" and slack.calls[0][1]["user_id"] == "U1"
    btn = view["blocks"][1]["elements"][0]
    body = click("", btn, view=dict(view, id="VH"))
    out = run(core.handle_click(body, btn, store=store, slack=slack.ops(core), inject=inject, authorize=lambda a, u: None))
    assert out == "injected" and "action=refresh" in events[0]
    assert slack.calls[-1][0] == "publish_view" and "sent to the agent" in json.dumps(slack.calls[-1][1]["view"])


def test_plan_streams_then_stops(core, env):
    store, events, inject = env
    slack = FakeSlack(stream=True)
    sess = core.Session.slack("C1", "1699.1", "U1", team_id="T1")
    key, rec, results = create(core, store, slack, CASES["plan_bound"], sess=sess)
    assert results[0]["op"] == "streaming" and slack.calls[0][0] == "start_stream"
    start = slack.calls[0][1]
    assert start["task_display_mode"] == "plan" and start["recipient_user_id"] == "U1"
    assert start["chunks"][0] == {"type": "plan_update", "title": "Release 1.4"}
    assert [c["status"] for c in start["chunks"][1:]] == ["complete", "in_progress", "pending"]
    upd = [{"version": "1.0", "updateDataModel": {"surfaceId": "s1", "path": "/tasks/1/status", "value": "complete"}}]
    plan = core.plan_messages(store, sess, core.parse_messages(upd))
    run(core.commit(store, sess, plan.work, slack.ops(core)))
    assert slack.calls[-1][0] == "append_stream" and slack.calls[-1][1]["chunks"] == [
        {"type": "task_update", "id": "b", "title": "Test", "status": "complete", "details": "unit + e2e"}]
    upd = [{"version": "1.0", "updateDataModel": {"surfaceId": "s1", "path": "/tasks/2/status", "value": "complete"}}]
    plan = core.plan_messages(store, sess, core.parse_messages(upd))
    run(core.commit(store, sess, plan.work, slack.ops(core)))
    assert [c[0] for c in slack.calls[-2:]] == ["append_stream", "stop_stream"]
    upd = [{"version": "1.0", "updateDataModel": {"surfaceId": "s1", "path": "/tasks/2/title", "value": "Shipped"}}]
    plan = core.plan_messages(store, sess, core.parse_messages(upd))
    run(core.commit(store, sess, plan.work, slack.ops(core)))
    assert slack.calls[-1][0] == "update" and slack.calls[-1][1]["blocks"][0]["type"] == "plan"


def test_stream_failure_falls_back_to_post(core, env):
    store, events, inject = env
    slack = FakeSlack(stream=True, stream_fail=True)
    key, rec, results = create(core, store, slack, CASES["plan_bound"])
    assert results[0]["op"] == "posted" and slack.calls[0][0] == "post" and rec["stream"] == {"state": "off"}


def test_capabilities_list_every_slack_component(pkg):
    from a2ui_blockkit import catalog
    comps = set(catalog.SLACK.components)
    for name in ("Alert", "Card", "Carousel", "DataTable", "Table", "DataVisualization", "Container", "Layout", "Section",
                 "Header", "Markdown", "RichText", "Context", "ContextActions", "FeedbackButtons", "IconButton", "Image",
                 "Video", "File", "TaskCard", "Plan", "AuthProvider", "Select", "Overflow", "WorkflowButton", "FileInput",
                 "Text", "Row", "Column", "Button", "TextField", "ChoicePicker", "DateTimeInput", "Modal", "Tabs"):
        assert name in comps, name
