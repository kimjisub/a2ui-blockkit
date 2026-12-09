"""Block Kit building blocks shared by the renderer modules: limits, ids and text helpers. Pure.

Every limit cites the Slack reference page it comes from (docs.slack.dev/reference/block-kit/...).
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

# --- limits (docs.slack.dev/reference/block-kit/...) ------------------------------------
MAX_BLOCKS = 50              # blocks per message (chat.postMessage); child blocks of layout/container count
MAX_MODAL_BLOCKS = 100       # blocks per modal / App Home view
MAX_VIEW_TEXT = 24           # modal title / submit / close labels
MAX_SECTION_TEXT = 3000      # blocks/section-block: text
MAX_FIELD_TEXT = 2000        # blocks/section-block: each fields item
MAX_FIELDS = 10              # blocks/section-block: fields
MAX_HEADER_TEXT = 150        # blocks/header-block
MAX_PLAIN_LABEL = 75         # block-elements/button-element: text; option text
MAX_BUTTON_VALUE = 2000      # block-elements/button-element: value
MAX_URL = 3000               # button url, image_url
MAX_ALT_TEXT = 2000          # image alt_text
MAX_ID = 255                 # action_id / block_id
MAX_CONTEXT_ELEMENTS = 10    # blocks/context-block
MAX_ACTION_ELEMENTS = 25     # blocks/actions-block
MAX_SELECT_OPTIONS = 100     # block-elements/select-menu-element
MAX_OPTION_VALUE = 150       # composition-objects/option-object: value
MAX_INLINE_CHOICES = 5       # radio buttons / checkboxes up to this many options, a select beyond (renderer choice)
MAX_RADIO_OPTIONS = 10       # block-elements/radio-button-group-element, checkboxes-element
MAX_MARKDOWN_CHARS = 12_000  # blocks/markdown-block: cumulative per payload
MAX_OVERFLOW_OPTIONS = 5     # block-elements/overflow-menu-element (2..5)
MAX_INPUT_LABEL = 2000       # blocks/input-block: label, hint
MAX_PLACEHOLDER = 150
MAX_FALLBACK_TEXT = 3000
MAX_TABLES = 1               # one table block per message (renderer choice; Slack renders one)
MAX_TABLE_ROWS = 100         # blocks/table-block
MAX_TABLE_COLUMNS = 20
MAX_TABLE_CHARS = 10_000
MAX_DATA_TABLE_ROWS = 201    # blocks/data-table-block (200 + header)
MAX_DATA_TABLE_CHARS = 20_000
MAX_CHARTS = 2               # blocks/data-visualization-block: per message
MAX_CHART_SERIES = 12
MAX_CHART_POINTS = 20
MAX_CHART_LABEL = 20
MAX_CHART_TITLE = 50
MAX_CARD_TITLE = 150         # blocks/card-block: title, subtitle
MAX_CARD_BODY = 200          # blocks/card-block: body, subtext
MAX_CARD_ACTIONS = 3
MAX_CAROUSEL_CARDS = 10      # blocks/carousel-block
MAX_ALERT_TEXT = 200         # blocks/alert-block
MAX_CONTAINER_CHILDREN = 10  # blocks/container-block
MAX_LAYOUT_ROWS = 5          # blocks/layout-block
MAX_LAYOUT_ITEMS = 3
MAX_CONTEXT_ACTIONS = 5      # blocks/context-actions-block
MAX_PLAN_TASKS = 50          # blocks/plan-block
MAX_TASK_SOURCES = 50        # chat.startStream: sources per task
MAX_CONFIRM_TITLE = 100      # composition-objects/confirmation-dialog-object
MAX_CONFIRM_TEXT = 300
MAX_CONFIRM_BUTTON = 30
MAX_FILE_INPUT_FILES = 10    # block-elements/file-input-element

ACTION_PREFIX = "a2ui:"
BUTTON_ACTION = ACTION_PREFIX + "btn:"
OVERFLOW_ACTION = BUTTON_ACTION + "ovf:"   # an overflow menu of borderless buttons (routes like a button)
INPUT_ACTION = ACTION_PREFIX + "in:"
TAB_ACTION = ACTION_PREFIX + "tab:"
MODAL_ACTION = ACTION_PREFIX + "modal:"
MODAL_CALLBACK = ACTION_PREFIX + "modal"
MAX_TAB_BUTTONS = 5     # more tabs than this become a static_select
BLOCK_PREFIX = ACTION_PREFIX + "b:"

# Block types each surface accepts as top-level blocks (beyond the classic set), from the block
# reference pages: alert "only supported in modals"; auth_provider "only supported in modals and
# Home tabs"; file "can't add this block to app surfaces directly". Card, carousel, data table,
# data visualization, context actions, task card and plan are documented with message payloads;
# the renderer only emits them in messages and falls back elsewhere.
MESSAGE_ONLY = frozenset({"card", "carousel", "data_table", "data_visualization", "context_actions", "task_card",
                          "plan", "table", "markdown"})
MODAL_ONLY = frozenset({"alert"})
VIEW_ONLY = frozenset({"auth_provider"})   # modal + home

Block = dict[str, Any]

# Workflow Builder link triggers (block-elements/workflow-button-element, trigger-object): Slack
# validates the trigger server-side and rejects the whole message ("invalid trigger url") for any
# other URL, so only this shape becomes a workflow_button; anything else degrades to a link button.
WORKFLOW_TRIGGER_URL = re.compile(r"^https://slack\.com/shortcuts/Ft[A-Z0-9]{6,}/[A-Za-z0-9]{6,}$")


def is_workflow_trigger_url(url: Any) -> bool:
    return isinstance(url, str) and bool(WORKFLOW_TRIGGER_URL.match(url))


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def clip(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: max(limit - 1, 0)].rstrip() + "…"


_MD_LINK = re.compile(r"(?<!!)\[([^\]]+)\]\((https?://[^)\s]+)\)")
_MD_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_MD_STRIKE = re.compile(r"~~(.+?)~~")
_MD_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_MD_BULLET = re.compile(r"^(\s*)[-*+]\s+")


_SLACK_TOKEN = re.compile(r"<(?:[@#][UWC][A-Z0-9]+(?:\|[^<>]*)?|!(?:here|channel|everyone)|!subteam\^[A-Z0-9]+(?:\|[^<>]*)?"
                          r"|!date\^\d+\^[^<>]+)>")


def md_to_mrkdwn(text: str) -> str:
    """Simple markdown (what A2UI Text allows) -> Slack mrkdwn, escaping &<> first. Slack mention
    syntax (``<@U…>``, ``<#C…>``, ``<!here>``, ``<!subteam^…>``, ``<!date^…>``) is kept."""
    keep: list[str] = []

    def stash(m: "re.Match[str]") -> str:
        keep.append(m.group(0))
        return f"\x01{len(keep) - 1}\x01"

    text = _SLACK_TOKEN.sub(stash, text or "")
    out = []
    for line in esc(text).split("\n"):
        m = _MD_HEADING.match(line)
        if m:
            line = f"*{m.group(2)}*"
        line = _MD_BULLET.sub(lambda mm: mm.group(1) + "• ", line)
        out.append(line)
    text = "\n".join(out)
    text = _MD_LINK.sub(lambda m: f"<{m.group(2)}|{m.group(1)}>", text)
    text = _MD_BOLD.sub(lambda m: "\x00" + (m.group(1) or m.group(2)) + "\x00", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"_\1_", text)  # *it* -> _it_
    text = text.replace("\x00", "*")
    text = _MD_STRIKE.sub(r"~\1~", text)
    return re.sub("\x01(\\d+)\x01", lambda m: keep[int(m.group(1))], text)


def plain(text: str) -> str:
    """Markdown stripped to plain text (labels, header, fallback)."""
    text = _MD_LINK.sub(r"\1", text or "")
    text = _MD_BOLD.sub(lambda m: m.group(1) or m.group(2), text)
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.M)
    return text.replace("`", "").strip()


def pt(text: str, limit: int = MAX_PLAIN_LABEL) -> dict:
    """A ``plain_text`` text object (emoji on), clipped."""
    return {"type": "plain_text", "text": clip(plain(text) or " ", limit), "emoji": True}


def mrkdwn(text: str, limit: int = MAX_SECTION_TEXT) -> dict:
    return {"type": "mrkdwn", "text": clip(text or " ", limit)}


def section_blocks(text: str) -> list[Block]:
    """One or more section blocks (split on lines so none exceeds 3000 chars)."""
    text = text.strip() or " "
    chunks, cur = [], ""
    for line in text.split("\n"):
        while len(line) > MAX_SECTION_TEXT:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(line[:MAX_SECTION_TEXT])
            line = line[MAX_SECTION_TEXT:]
        if len(cur) + len(line) + 1 > MAX_SECTION_TEXT:
            chunks.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        chunks.append(cur)
    return [{"type": "section", "text": {"type": "mrkdwn", "text": c}} for c in chunks]


def short_id(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def safe_id(prefix: str, raw: str) -> str:
    candidate = prefix + raw
    return candidate if len(candidate) <= MAX_ID else prefix + short_id(raw)


def is_http_url(url: str) -> bool:
    return isinstance(url, str) and url.startswith(("http://", "https://"))


def confirm_object(spec: Any) -> Any:
    """``composition-objects/confirmation-dialog-object`` from ``{title, text, confirm, deny, style}``
    (already resolved strings); ``None`` when *spec* is not a dict with a text."""
    if not isinstance(spec, dict) or not str(spec.get("text") or "").strip():
        return None
    out: Block = {"title": pt(str(spec.get("title") or "Are you sure?"), MAX_CONFIRM_TITLE),
                  "text": pt(str(spec.get("text")), MAX_CONFIRM_TEXT),
                  "confirm": pt(str(spec.get("confirm") or "Confirm"), MAX_CONFIRM_BUTTON),
                  "deny": pt(str(spec.get("deny") or "Cancel"), MAX_CONFIRM_BUTTON)}
    if spec.get("style") in ("primary", "danger"):
        out["style"] = spec["style"]
    return out
