"""Static checks of emitted Block Kit against the documented Slack limits. Pure.

``lint_blocks(blocks, surface)`` returns a list of problems (empty = within every limit this module
knows). It is what the golden tests run over every fixture, and hosts can call it before sending.
It checks structure and limits from the reference pages, not Slack's server-side acceptance (for
example unfurl domains for video blocks, or whether a beta block is enabled for a workspace).
"""
from __future__ import annotations

from typing import Any

from .blockkit import (MAX_ACTION_ELEMENTS, MAX_ALERT_TEXT, MAX_BLOCKS, MAX_CARD_ACTIONS, MAX_CARD_BODY,
                       MAX_CARD_TITLE, MAX_CAROUSEL_CARDS, MAX_CHART_LABEL, MAX_CHART_POINTS, MAX_CHART_SERIES,
                       MAX_CHART_TITLE, MAX_CHARTS, MAX_CONTAINER_CHILDREN, MAX_CONTEXT_ACTIONS, MAX_CONTEXT_ELEMENTS,
                       MAX_DATA_TABLE_CHARS, MAX_DATA_TABLE_ROWS, MAX_FIELD_TEXT, MAX_FIELDS, MAX_HEADER_TEXT, MAX_ID,
                       MAX_LAYOUT_ITEMS, MAX_LAYOUT_ROWS, MAX_MARKDOWN_CHARS, MAX_MODAL_BLOCKS, MAX_OPTION_VALUE,
                       MAX_OVERFLOW_OPTIONS, MAX_PLAIN_LABEL, MAX_PLAN_TASKS, MAX_SECTION_TEXT, MAX_SELECT_OPTIONS,
                       MAX_TABLE_CHARS, MAX_TABLE_COLUMNS, MAX_TABLE_ROWS, is_workflow_trigger_url)
from .slack_blocks import CONTAINER_CHILDREN, LAYOUT_CHILDREN, block_weight

CLASSIC = frozenset({"actions", "context", "divider", "header", "image", "input", "rich_text", "section", "video"})
MESSAGE = CLASSIC | {"markdown", "table", "card", "carousel", "data_table", "data_visualization", "context_actions",
                     "task_card", "plan", "layout", "container"}
MODAL = CLASSIC | {"alert", "auth_provider", "layout", "container"}
HOME = CLASSIC | {"auth_provider", "layout", "container"}
SURFACE_BLOCKS = {"message": MESSAGE, "modal": MODAL, "home": HOME}


def _text_len(obj: Any) -> int:
    return len(obj.get("text") or "") if isinstance(obj, dict) else len(str(obj or ""))


def lint_blocks(blocks: list, surface: str = "message") -> list[str]:
    problems: list[str] = []
    allowed = SURFACE_BLOCKS.get(surface, MESSAGE)
    limit = MAX_BLOCKS if surface == "message" else MAX_MODAL_BLOCKS
    total = sum(block_weight(b) for b in blocks)
    if total > limit:
        problems.append(f"{total} blocks > {limit}")
    ids: set[str] = set()
    counts = {"table": 0, "data_visualization": 0, "markdown": 0, "data_table_chars": 0}

    def el_id(el: dict, where: str) -> None:
        aid = el.get("action_id")
        if aid is not None and len(str(aid)) > MAX_ID:
            problems.append(f"{where}: action_id longer than {MAX_ID}")

    def element(el: dict, where: str) -> None:
        if not isinstance(el, dict):
            problems.append(f"{where}: element is not an object")
            return
        el_id(el, where)
        t = el.get("type")
        if t in ("button", "workflow_button") and _text_len(el.get("text")) > MAX_PLAIN_LABEL:
            problems.append(f"{where}: button text > {MAX_PLAIN_LABEL}")
        if t == "overflow" and not 2 <= len(el.get("options") or []) <= MAX_OVERFLOW_OPTIONS:
            problems.append(f"{where}: overflow needs 2-{MAX_OVERFLOW_OPTIONS} options")
        for opt in el.get("options") or []:
            if len(str(opt.get("value") or "")) > MAX_OPTION_VALUE:
                problems.append(f"{where}: option value > {MAX_OPTION_VALUE}")
            if _text_len(opt.get("text")) > MAX_PLAIN_LABEL:
                problems.append(f"{where}: option text > {MAX_PLAIN_LABEL}")
        if len(el.get("options") or []) > MAX_SELECT_OPTIONS:
            problems.append(f"{where}: more than {MAX_SELECT_OPTIONS} options")
        if t == "workflow_button" and not ((el.get("workflow") or {}).get("trigger") or {}).get("url"):
            problems.append(f"{where}: workflow_button needs workflow.trigger.url")
        elif t == "workflow_button" and not is_workflow_trigger_url(el["workflow"]["trigger"]["url"]):
            problems.append(f"{where}: workflow_button trigger url is not a Workflow Builder link trigger "
                            "(Slack rejects the message with invalid trigger url)")
        if t == "rich_text_input" and surface == "message":
            problems.append(f"{where}: rich_text_input is not accepted in messages (modals and App Home only)")
        if t == "file_input" and surface != "modal":
            problems.append(f"{where}: file_input only works in modals")

    def block(b: dict, where: str, parent: str = "") -> None:
        t = b.get("type")
        bid = b.get("block_id")
        if bid is not None:
            if bid in ids:
                problems.append(f"{where}: duplicate block_id {bid}")
            ids.add(bid)
            if len(str(bid)) > MAX_ID:
                problems.append(f"{where}: block_id longer than {MAX_ID}")
        if parent == "layout" and t not in LAYOUT_CHILDREN:
            problems.append(f"{where}: {t} not allowed in a layout")
        elif parent == "container" and t not in CONTAINER_CHILDREN:
            problems.append(f"{where}: {t} not allowed in a container")
        elif not parent and t not in allowed:
            problems.append(f"{where}: {t} block not supported in {surface}")
        if t == "section":
            if "text" not in b and "fields" not in b:
                problems.append(f"{where}: section needs text or fields")
            if _text_len(b.get("text")) > MAX_SECTION_TEXT:
                problems.append(f"{where}: section text > {MAX_SECTION_TEXT}")
            if len(b.get("fields") or []) > MAX_FIELDS or any(_text_len(f) > MAX_FIELD_TEXT for f in b.get("fields") or []):
                problems.append(f"{where}: section fields over limit")
            if b.get("accessory"):
                element(b["accessory"], where + ".accessory")
        elif t == "header" and _text_len(b.get("text")) > MAX_HEADER_TEXT:
            problems.append(f"{where}: header > {MAX_HEADER_TEXT}")
        elif t == "actions":
            els = b.get("elements") or []
            if not els or len(els) > MAX_ACTION_ELEMENTS:
                problems.append(f"{where}: actions needs 1-{MAX_ACTION_ELEMENTS} elements")
            for i, el in enumerate(els):
                element(el, f"{where}.elements[{i}]")
        elif t == "context" and not 1 <= len(b.get("elements") or []) <= MAX_CONTEXT_ELEMENTS:
            problems.append(f"{where}: context needs 1-{MAX_CONTEXT_ELEMENTS} elements")
        elif t == "input":
            element(b.get("element") or {}, where + ".element")
        elif t == "markdown":
            counts["markdown"] += len(b.get("text") or "")
        elif t == "table":
            counts["table"] += 1
            rows = b.get("rows") or []
            if len(rows) > MAX_TABLE_ROWS or any(len(r) > MAX_TABLE_COLUMNS for r in rows):
                problems.append(f"{where}: table over {MAX_TABLE_ROWS} rows / {MAX_TABLE_COLUMNS} columns")
            if sum(len(c.get("text") or "") for r in rows for c in r) > MAX_TABLE_CHARS:
                problems.append(f"{where}: table over {MAX_TABLE_CHARS} chars")
        elif t == "data_table":
            rows = b.get("rows") or []
            if not b.get("caption"):
                problems.append(f"{where}: data_table needs a caption")
            if not 2 <= len(rows) <= MAX_DATA_TABLE_ROWS or len({len(r) for r in rows}) > 1:
                problems.append(f"{where}: data_table needs 2-{MAX_DATA_TABLE_ROWS} equal-width rows")
            if any(c.get("type") == "rich_text" for c in rows[0] if rows):
                problems.append(f"{where}: data_table header cannot use rich_text")
            for r in rows[1:]:
                for c in r:
                    if c.get("type") == "action_cell":
                        element(c.get("element") or {}, where + ".action_cell")
            counts["data_table_chars"] += sum(len(c.get("text") or "") for r in rows for c in r)
            ps = b.get("page_size")
            if ps is not None and not 1 <= ps <= 100:
                problems.append(f"{where}: page_size must be 1-100")
        elif t == "data_visualization":
            counts["data_visualization"] += 1
            chart = b.get("chart") or {}
            if len(b.get("title") or "") > MAX_CHART_TITLE:
                problems.append(f"{where}: chart title > {MAX_CHART_TITLE}")
            if chart.get("type") == "pie":
                segs = chart.get("segments") or []
                if not 1 <= len(segs) <= MAX_CHART_SERIES or any(s["value"] <= 0 or len(s["label"]) > MAX_CHART_LABEL for s in segs):
                    problems.append(f"{where}: pie segments invalid")
            else:
                cats = (chart.get("axis_config") or {}).get("categories") or []
                series = chart.get("series") or []
                if not 1 <= len(cats) <= MAX_CHART_POINTS or not 1 <= len(series) <= MAX_CHART_SERIES:
                    problems.append(f"{where}: chart categories / series out of range")
                if len({s.get("name") for s in series}) != len(series):
                    problems.append(f"{where}: series names must be unique")
                for s in series:
                    if [d.get("label") for d in s.get("data") or []] != cats:
                        problems.append(f"{where}: series {s.get('name')} must have one point per category")
        elif t == "card":
            if not any(k in b for k in ("hero_image", "title", "actions", "body")):
                problems.append(f"{where}: card needs hero_image, title, actions or body")
            for k, lim in (("title", MAX_CARD_TITLE), ("subtitle", MAX_CARD_TITLE), ("body", MAX_CARD_BODY), ("subtext", MAX_CARD_BODY)):
                if _text_len(b.get(k)) > lim:
                    problems.append(f"{where}: card {k} > {lim}")
            if len(b.get("actions") or []) > MAX_CARD_ACTIONS:
                problems.append(f"{where}: card has more than {MAX_CARD_ACTIONS} actions")
            if "icon" in b and "slack_icon" in b:
                problems.append(f"{where}: card icon and slack_icon are exclusive")
            for i, el in enumerate(b.get("actions") or []):
                element(el, f"{where}.actions[{i}]")
        elif t == "carousel":
            cards = b.get("elements") or []
            if not 1 <= len(cards) <= MAX_CAROUSEL_CARDS or any(c.get("type") != "card" for c in cards):
                problems.append(f"{where}: carousel needs 1-{MAX_CAROUSEL_CARDS} cards")
            for i, c in enumerate(cards):
                block(c, f"{where}.elements[{i}]", parent="carousel")
        elif t == "alert":
            if b.get("level", "default") not in ("default", "info", "warning", "error", "success"):
                problems.append(f"{where}: bad alert level")
            if _text_len(b.get("text")) > MAX_ALERT_TEXT:
                problems.append(f"{where}: alert text > {MAX_ALERT_TEXT}")
        elif t == "container":
            kids = b.get("child_blocks") or []
            if not (b.get("title") or b.get("rich_text_title")):
                problems.append(f"{where}: container needs a title")
            if not 1 <= len(kids) <= MAX_CONTAINER_CHILDREN:
                problems.append(f"{where}: container needs 1-{MAX_CONTAINER_CHILDREN} child blocks")
            for i, k in enumerate(kids):
                block(k, f"{where}.child_blocks[{i}]", parent="container")
        elif t == "layout":
            rows = b.get("rows") or []
            if not b.get("label"):
                problems.append(f"{where}: layout needs a label")
            if not 1 <= len(rows) <= MAX_LAYOUT_ROWS or any(not 1 <= len(r.get("items") or []) <= MAX_LAYOUT_ITEMS for r in rows):
                problems.append(f"{where}: layout needs 1-{MAX_LAYOUT_ROWS} rows of 1-{MAX_LAYOUT_ITEMS} items")
            for ri, r in enumerate(rows):
                heavy = [it for it in r.get("items") or [] if (it.get("block") or {}).get("type") in
                         ("carousel", "data_table", "data_visualization")]
                if len(heavy) > 1:
                    problems.append(f"{where}.rows[{ri}]: carousel / data_table / data_visualization cannot share a row")
                for ii, it in enumerate(r.get("items") or []):
                    block(it.get("block") or {}, f"{where}.rows[{ri}].items[{ii}]", parent="layout")
        elif t == "context_actions":
            els = b.get("elements") or []
            if not 1 <= len(els) <= MAX_CONTEXT_ACTIONS or any(e.get("type") not in ("feedback_buttons", "icon_button") for e in els):
                problems.append(f"{where}: context_actions needs 1-{MAX_CONTEXT_ACTIONS} feedback / icon buttons")
            for e in els:
                el_id(e, where)
        elif t == "plan":
            tasks = b.get("tasks") or []
            if len(tasks) > MAX_PLAN_TASKS or len({x.get("task_id") for x in tasks}) != len(tasks):
                problems.append(f"{where}: plan needs ≤{MAX_PLAN_TASKS} tasks with unique task_id")
            if any(x.get("status") not in ("in_progress", "complete", "error") for x in tasks):
                problems.append(f"{where}: task status must be in_progress, complete or error")
        elif t == "task_card":
            if not b.get("task_id") or not b.get("title") or b.get("status") not in ("in_progress", "complete", "error"):
                problems.append(f"{where}: task_card needs task_id, title, status")
        elif t == "auth_provider":
            if not b.get("value") or not b.get("name") or not isinstance(b.get("is_connected"), bool):
                problems.append(f"{where}: auth_provider needs value, name, is_connected")
        elif t == "video":
            for k in ("alt_text", "title", "thumbnail_url", "video_url"):
                if not b.get(k):
                    problems.append(f"{where}: video needs {k}")

    for i, b in enumerate(blocks or []):
        block(b, f"blocks[{i}]")
    if counts["table"] > 1:
        problems.append("more than one table block")
    if counts["data_visualization"] > MAX_CHARTS:
        problems.append(f"more than {MAX_CHARTS} data visualizations")
    if counts["markdown"] > MAX_MARKDOWN_CHARS:
        problems.append(f"markdown over {MAX_MARKDOWN_CHARS} chars")
    if counts["data_table_chars"] > MAX_DATA_TABLE_CHARS:
        problems.append(f"data tables over {MAX_DATA_TABLE_CHARS} chars")
    return problems
