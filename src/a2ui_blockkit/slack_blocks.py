"""Renderer mappings for the Slack catalog: one ``s_<Component>`` method per Slack-native component,
mixed into :class:`a2ui_blockkit.renderer._Renderer`. Pure (no I/O).

Every mapping cites the Block Kit reference page it follows. Blocks Slack documents for one
surface only, and blocks newer clients may not draw, fall back to classic blocks:

* ``alert`` -> only in modals (doc: "Alert blocks are currently only supported in modals");
* ``auth_provider`` -> only in modals and App Home;
* ``card`` / ``carousel`` / ``data_table`` / ``data_visualization`` / ``context_actions`` /
  ``task_card`` / ``plan`` / ``table`` / ``markdown`` -> messages (documented with message payloads);
* ``file`` -> never (doc: apps "can't add this block to app surfaces directly").

``safe`` renders (after Slack rejected a payload with ``invalid_blocks``) never use these blocks.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from . import catalog as _catalog
from . import richtext
from .blockkit import (BLOCK_PREFIX, BUTTON_ACTION, INPUT_ACTION, MAX_ALERT_TEXT, MAX_ALT_TEXT, MAX_BUTTON_VALUE,
                       MAX_CARD_ACTIONS, MAX_CARD_BODY, MAX_CARD_TITLE, MAX_CAROUSEL_CARDS, MAX_CHART_LABEL,
                       MAX_CHART_POINTS, MAX_CHART_SERIES, MAX_CHART_TITLE, MAX_CHARTS, MAX_CONTAINER_CHILDREN,
                       MAX_CONTEXT_ACTIONS, MAX_CONTEXT_ELEMENTS, MAX_DATA_TABLE_CHARS, MAX_DATA_TABLE_ROWS,
                       MAX_FIELD_TEXT, MAX_FIELDS, MAX_FILE_INPUT_FILES, MAX_HEADER_TEXT, MAX_INPUT_LABEL,
                       MAX_LAYOUT_ITEMS, MAX_LAYOUT_ROWS, MAX_MARKDOWN_CHARS, MAX_OPTION_VALUE, MAX_OVERFLOW_OPTIONS,
                       MAX_PLACEHOLDER, MAX_PLAIN_LABEL, MAX_PLAN_TASKS, MAX_SECTION_TEXT, MAX_SELECT_OPTIONS,
                       MAX_TABLE_COLUMNS, MAX_TASK_SOURCES, MAX_URL, ACTION_PREFIX, Block, clip, confirm_object, esc,
                       is_http_url, is_workflow_trigger_url, md_to_mrkdwn, mrkdwn, plain, pt, safe_id, section_blocks)
from .functions import Scope, join_path, to_bool, to_text

WORKFLOW_ACTION = ACTION_PREFIX + "wf:"   # workflow buttons start a workflow; Slack handles them
DOCS = "https://docs.slack.dev/reference/block-kit/"

# blocks/layout-block "Allowed child block types"; blocks/container-block "Supported child blocks"
LAYOUT_CHILDREN = frozenset({"actions", "alert", "card", "carousel", "container", "context", "data_table",
                             "data_visualization", "divider", "file", "header", "image", "input", "rich_text",
                             "section", "table", "video"})
CONTAINER_CHILDREN = frozenset({"actions", "context", "divider", "file", "header", "image", "input", "layout",
                                "rich_text", "section", "table", "video"})
_WIDE = frozenset({"carousel", "data_table", "data_visualization"})   # cannot share a layout row
SLACK_ICONS = ("archive", "book", "bookmark", "bot", "bug", "calendar", "call", "caret-left", "caret-right", "check",
               "clipboard", "code", "comment", "compass", "copy", "cube", "download", "edit", "email", "eye-closed",
               "eye-open", "file", "flag", "folder", "gear", "globe", "heart", "help", "image", "info", "key",
               "lightbulb", "link", "map", "mobile", "new-window", "pin", "plus", "refine", "refresh", "rocket", "save",
               "screen", "share", "sparkle", "star", "star-filled", "tag", "thumbs-down", "thumbs-up", "trash",
               "upload", "user", "warning")
_ALERT_ICON = {"info": "ℹ️", "warning": "⚠️", "error": "🚨", "success": "✅", "default": "📣"}
_TASK_ICON = {"pending": "⏳", "in_progress": "🔄", "complete": "✅", "error": "❌"}
_SELECT_KINDS = {"static": "static_select", "external": "external_select", "users": "users_select",
                 "conversations": "conversations_select", "channels": "channels_select"}
_SECTION_ACCESSORIES = frozenset({"button", "checkboxes", "datepicker", "image", "multi_static_select",
                                  "multi_external_select", "multi_users_select", "multi_conversations_select",
                                  "multi_channels_select", "overflow", "radio_buttons", "static_select",
                                  "external_select", "users_select", "conversations_select", "channels_select",
                                  "timepicker", "workflow_button"})


def block_weight(block: Block) -> int:
    """Blocks a block counts for against the per-message limit (layout / container children count)."""
    t = block.get("type")
    if t == "layout":
        return 1 + sum(block_weight(it.get("block") or {}) for row in block.get("rows") or [] for it in row.get("items") or [])
    if t == "container":
        return 1 + sum(block_weight(b) for b in block.get("child_blocks") or [])
    return 1


def has_interactive(block: Block) -> bool:
    t = block.get("type")
    if t in ("actions", "input", "context_actions", "data_table"):
        return True
    if t == "section" and isinstance(block.get("accessory"), dict) and block["accessory"].get("type") != "image":
        return True
    if t == "card":
        return bool(block.get("actions"))
    if t == "carousel":
        return any(has_interactive(c) for c in block.get("elements") or [])
    if t == "layout":
        return any(has_interactive(it.get("block") or {}) for row in block.get("rows") or [] for it in row.get("items") or [])
    if t == "container":
        return any(has_interactive(b) for b in block.get("child_blocks") or [])
    return False


class SlackBlocksMixin:
    """Slack catalog component mappings (``s_*``) and the nesting helpers they share."""

    _nested = 0
    _layout_depth = 0
    _charts = 0
    _dt_chars = 0

    # helpers -----------------------------------------------------------------------
    def _native(self, comp: dict) -> bool:
        """Use the new Slack blocks for *comp*: the surface or component uses the Slack catalog (or
        ``@metadata.extensions.slack.native: true``), unless ``native: false`` or a ``safe`` render."""
        if self.safe:
            return False
        ext = self._ext(comp)
        if ext.get("native") is False:
            return False
        if ext.get("native") is True:
            return True
        cat = _catalog.canonical(str(comp.get("@catalogId") or self.catalog_id))
        return cat == _catalog.SLACK_CATALOG_ID

    def _capture(self, kids: list, depth: int, stack: set) -> list[Block]:
        """Render *kids* into a separate block list (for nesting inside layout / container / card)."""
        saved, self.blocks = self.blocks, []
        self._nested += 1
        try:
            for kid, kctx in kids:
                self.node(kid, kctx, depth + 1, stack)
            out = self._merge_list(self.blocks)
        finally:
            self.blocks = saved
            self._nested -= 1
        return out

    def _resolve_list(self, value: Any, ctx: Scope) -> list:
        got = self.ev.resolve(value, ctx)
        return got if isinstance(got, list) else []

    def _bound_path(self, value: Any, ctx: Scope) -> Optional[str]:
        if isinstance(value, dict) and isinstance(value.get("@path"), str):
            return join_path(ctx.path, value["@path"])
        return None

    def _btn_value(self, cid: str, scope: str, **extra: Any) -> str:
        value = json.dumps({"c": cid, "p": scope, **extra}, ensure_ascii=False, separators=(",", ":"))
        return value if len(value) <= MAX_BUTTON_VALUE else json.dumps({"c": cid, **extra})[:MAX_BUTTON_VALUE]

    def _confirm(self, raw: Any, ctx: Scope) -> Optional[dict]:
        """composition-objects/confirmation-dialog-object from ``{title, text, confirm, deny, style}``."""
        if not isinstance(raw, dict):
            return None
        return confirm_object({k: self._str(v, ctx) if k != "style" else v for k, v in raw.items()})

    def _event_button(self, cid: str, comp: dict, ctx: Scope, label: str, *, style: Any = None,
                      suffix: str = "", extra: Optional[dict] = None, scope: Optional[str] = None) -> Block:
        """A Slack button bound to *comp*'s ``action`` (registered in ``self.buttons``)."""
        inst = self._inst(cid, ctx) + suffix
        aid = self._uid(safe_id(BUTTON_ACTION, inst))
        scope = ctx.path if scope is None else scope
        button: Block = {"type": "button", "action_id": aid, "text": pt(label or cid),
                         "value": self._btn_value(cid, scope)}
        if style in ("primary", "danger"):
            button["style"] = style
        self.buttons[aid] = {"component": cid, "scope": scope, **({"extra": extra} if extra else {})}
        return button

    def _image_element(self, url: str, alt: str, slack_file: Any = None) -> Optional[Block]:
        """block-elements/image-element (``image_url`` or ``slack_file``)."""
        if isinstance(slack_file, dict) and (slack_file.get("id") or slack_file.get("url")):
            sf = {k: str(slack_file[k]) for k in ("id", "url") if slack_file.get(k)}
            return {"type": "image", "slack_file": sf, "alt_text": clip(alt or "image", MAX_ALT_TEXT)}
        if not is_http_url(url):
            return None
        return {"type": "image", "image_url": clip(url, MAX_URL), "alt_text": clip(alt or "image", MAX_ALT_TEXT)}

    def _rich(self, value: Any, ctx: Scope) -> Optional[dict]:
        """A ``rich_text`` object from a markdown string (or raw rich text elements)."""
        if isinstance(value, dict) and value.get("type") == "rich_text":
            els = richtext.sanitize(value.get("elements"))
            return {"type": "rich_text", "elements": els} if els else None
        text = self._str(value, ctx) if value is not None else ""
        return richtext.markdown_to_rich_text(text) if text.strip() else None

    # Header / Markdown / Alert -------------------------------------------------------
    def s_Header(self, cid, comp, ctx, depth, stack):
        """blocks/header-block: plain_text, 150 chars."""
        text = self._str(comp.get("text"), ctx)
        self._fallback(comp, ctx, plain(text))
        self.blocks.append({"type": "header", "text": pt(text, MAX_HEADER_TEXT)})

    def s_Markdown(self, cid, comp, ctx, depth, stack):
        """blocks/markdown-block: standard markdown, 12,000 chars cumulative per payload; not allowed
        inside layout blocks, so nested / modal / safe renders convert to mrkdwn sections."""
        text = self._str(comp.get("text"), ctx)
        self._fallback(comp, ctx, plain(text))
        if self.mode == "message" and not self.safe and not self._nested and not self._in_attachment \
                and self._md_chars + len(text) <= MAX_MARKDOWN_CHARS:
            self._md_chars += len(text)
            self.blocks.append({"type": "markdown", "text": text or " "})
        else:
            self.blocks.extend(section_blocks(md_to_mrkdwn(text)))

    def s_Alert(self, cid, comp, ctx, depth, stack):
        """blocks/alert-block (modals only): ``text`` (200 chars), ``level``. Messages and App Home get a
        section with a level emoji."""
        text = self._str(comp.get("text"), ctx)
        level = comp.get("level") if comp.get("level") in _ALERT_ICON else "default"
        self._fallback(comp, ctx, plain(text))
        if self.mode == "modal" and not self.safe:
            if len(text) > MAX_ALERT_TEXT:
                self.warnings.append(f"{cid}: alert text cut to {MAX_ALERT_TEXT} chars")
            self.blocks.append({"type": "alert", "text": mrkdwn(md_to_mrkdwn(text), MAX_ALERT_TEXT), "level": level})
            return
        self.blocks.extend(section_blocks(f"{_ALERT_ICON[level]} {md_to_mrkdwn(text)}"))

    # Section / Context / RichText ------------------------------------------------------
    def s_Section(self, cid, comp, ctx, depth, stack):
        """blocks/section-block: ``text`` (3000), ``fields`` (≤10 × 2000), ``accessory`` (one
        compatible element: button, overflow, select, checkboxes, radio, date/time picker, image,
        workflow button), ``expand``."""
        text = self._str(comp.get("text"), ctx) if comp.get("text") is not None else ""
        fields_raw = self.ev.resolve(comp.get("fields"), ctx) if comp.get("fields") is not None else []
        fields = [to_text(f) for f in (fields_raw if isinstance(fields_raw, list) else [])]
        if len(fields) > MAX_FIELDS:
            self.warnings.append(f"{cid}: section fields cut to {MAX_FIELDS}")
        self._fallback(comp, ctx, " ".join(plain(x) for x in [text, *fields] if x))
        block: Block = {"type": "section"}
        if text.strip():
            block["text"] = mrkdwn(md_to_mrkdwn(text), MAX_SECTION_TEXT)
        if fields:
            block["fields"] = [mrkdwn(md_to_mrkdwn(f) or " ", MAX_FIELD_TEXT) for f in fields[:MAX_FIELDS]]
        if "text" not in block and "fields" not in block:
            block["text"] = mrkdwn(" ")
        if comp.get("expand") is True:
            block["expand"] = True
        trailing: list[Block] = []
        acc = comp.get("accessory")
        if acc is not None:
            got = self._capture([(str(acc), ctx)], depth, stack)
            element, bid = self._as_accessory(got)
            if element is not None:
                block["accessory"] = element
                if bid:
                    block["block_id"] = bid
                    if bid in self._input_blocks:
                        self._input_blocks[bid] = (block, self._input_blocks[bid][1])
            else:
                trailing = got  # not an accessory element: render it below the section
        self.blocks.append(block)
        self.blocks.extend(trailing)

    def _as_accessory(self, got: list[Block]) -> tuple[Optional[Block], Optional[str]]:
        if len(got) != 1:
            return None, None
        b = got[0]
        if b.get("type") == "image":
            el = {k: v for k, v in b.items() if k in ("image_url", "slack_file", "alt_text")}
            return dict(type="image", **el), None
        if b.get("type") == "actions" and len(b.get("elements") or []) == 1:
            el = b["elements"][0]
            return (el, b.get("block_id")) if el.get("type") in _SECTION_ACCESSORIES else (None, None)
        if b.get("type") == "input" and (b.get("element") or {}).get("type") in _SECTION_ACCESSORIES:
            return b["element"], b.get("block_id")
        return None, None

    def s_Context(self, cid, comp, ctx, depth, stack):
        """blocks/context-block: up to 10 image / text elements (Text, Icon, Image children)."""
        elements, texts = [], []
        for kid, kctx in self.children_of(comp, ctx):
            c = self.components.get(kid) or {}
            kind = c.get("component")
            if kind == "Image":
                el = self._image_element(self._str(c.get("url"), kctx), self._str(c.get("description"), kctx),
                                         self._ext(c).get("slackFile"))
                if el:
                    elements.append(el)
            elif kind == "Icon":
                elements.append({"type": "mrkdwn", "text": self._icon(c, kctx)})
            elif kind == "Text":
                t = self._str(c.get("text"), kctx)
                texts.append(plain(t))
                elements.append(mrkdwn(md_to_mrkdwn(t) or " "))
            else:
                self.warnings.append(f"{cid}: Context only holds Text, Icon and Image ({kid} is {kind})")
        if len(elements) > MAX_CONTEXT_ELEMENTS:
            self.warnings.append(f"{cid}: context cut to {MAX_CONTEXT_ELEMENTS} elements")
        self.fallback.extend(texts)
        self.blocks.append({"type": "context", "elements": elements[:MAX_CONTEXT_ELEMENTS] or [mrkdwn(" ")]})

    def s_RichText(self, cid, comp, ctx, depth, stack):
        """blocks/rich-text-block: sections, bullet / ordered lists (nested), quotes, preformatted code,
        bold / italic / strike / code, links, emoji, user / channel / user group mentions,
        broadcasts, dates, colours. ``text`` is markdown with Slack mention syntax; ``elements``
        passes documented rich text elements through."""
        rich = None
        if isinstance(comp.get("elements"), list):
            els = richtext.sanitize(self.ev.resolve(comp.get("elements"), ctx))
            rich = {"type": "rich_text", "elements": els} if els else None
        if rich is None:
            rich = self._rich(comp.get("text"), ctx) or richtext.markdown_to_rich_text(" ")
        self._fallback(comp, ctx, richtext.plain_text(rich))
        self.blocks.append(rich)

    # Card / Carousel ---------------------------------------------------------------------
    def s_Card(self, cid, comp, ctx, depth, stack):
        """blocks/card-block: ``title`` / ``subtitle`` (150), ``body`` / ``subtext`` (200), ``heroImage``,
        ``iconUrl`` or ``slackIcon``, up to 3 action buttons. A basic Card (``child``) becomes a native
        card when its content fits (heading Text, Text, Image, ≤3 Buttons); otherwise, and outside
        messages, it renders like the basic Card."""
        native_fields = {k for k in ("title", "subtitle", "body", "subtext", "heroImage", "actions") if comp.get(k) is not None}
        spec = self._card_spec(cid, comp, ctx) if native_fields else self._infer_card(comp, ctx)
        if spec is None:
            return self.c_Card(cid, comp, ctx, depth, stack)
        native = self.mode == "message" and self._native(comp) and not self._in_attachment
        actions = [a for a in spec["actions"] if a is not None]
        buttons = []
        if actions:
            got = self._capture([(a, ctx) for a in actions[:MAX_CARD_ACTIONS]], depth, stack)
            for b in got:
                buttons += [e for e in b.get("elements") or [] if b.get("type") == "actions" and e.get("type") == "button"]
            if len(actions) > MAX_CARD_ACTIONS:
                self.warnings.append(f"{cid}: card keeps the first {MAX_CARD_ACTIONS} actions")
        self.fallback.append(" ".join(x for x in (plain(spec["title"]), plain(spec["body"])) if x))
        if native:
            block: Block = {"type": "card"}
            hero = self._image_element(spec["hero"], spec["hero_alt"] or spec["title"] or "image")
            if hero:
                block["hero_image"] = hero
            icon = self._image_element(spec["icon"], spec["title"] or "icon")
            if icon:
                block["icon"] = icon
            elif spec["slack_icon"] in SLACK_ICONS:
                block["slack_icon"] = {"type": "icon", "name": spec["slack_icon"]}
            for key, limit in (("title", MAX_CARD_TITLE), ("subtitle", MAX_CARD_TITLE), ("body", MAX_CARD_BODY),
                               ("subtext", MAX_CARD_BODY)):
                if spec[key]:
                    if len(spec[key]) > limit:
                        self.warnings.append(f"{cid}: card {key} cut to {limit} chars")
                    block[key] = mrkdwn(md_to_mrkdwn(spec[key]), limit)
            if buttons:
                block["actions"] = buttons
            if not any(k in block for k in ("hero_image", "title", "actions", "body")):
                block["body"] = mrkdwn(" ")
            self.blocks.append(block)
            return
        # Fallback: classic blocks in the card's reading order.
        if depth > 0 and self.blocks and self.blocks[-1].get("type") != "divider":
            self.blocks.append({"type": "divider"})
        head = "\n".join(x for x in (f"*{esc(plain(spec['title']))}*" if spec["title"] else "",
                                       md_to_mrkdwn(spec["subtitle"])) if x)
        if head or spec["body"]:
            sec: Block = {"type": "section", "text": mrkdwn("\n".join(x for x in (head, md_to_mrkdwn(spec["body"])) if x))}
            icon = self._image_element(spec["icon"], spec["title"] or "icon")
            if icon:
                sec["accessory"] = icon
            self.blocks.append(sec)
        hero = self._image_element(spec["hero"], spec["hero_alt"] or spec["title"] or "image")
        if hero:
            self.blocks.append(dict(hero, type="image"))
        if spec["subtext"]:
            self.blocks.append({"type": "context", "elements": [mrkdwn(md_to_mrkdwn(spec["subtext"]))]})
        if buttons:
            self.blocks.append({"type": "actions", "elements": buttons, "_merge": True})

    def _card_spec(self, cid: str, comp: dict, ctx: Scope) -> dict:
        hero = comp.get("heroImage")
        hero_url = self._str(hero.get("url"), ctx) if isinstance(hero, dict) else self._str(hero, ctx) if hero else ""
        hero_alt = self._str(hero.get("description"), ctx) if isinstance(hero, dict) else ""
        actions = comp.get("actions")
        return {"title": self._str(comp.get("title"), ctx) if comp.get("title") is not None else "",
                "subtitle": self._str(comp.get("subtitle"), ctx) if comp.get("subtitle") is not None else "",
                "body": self._str(comp.get("body"), ctx) if comp.get("body") is not None else "",
                "subtext": self._str(comp.get("subtext"), ctx) if comp.get("subtext") is not None else "",
                "hero": hero_url, "hero_alt": hero_alt,
                "icon": self._str(comp.get("iconUrl"), ctx) if comp.get("iconUrl") else "",
                "slack_icon": str(comp.get("slackIcon") or ""),
                "actions": [str(a) for a in actions] if isinstance(actions, list) else []}

    def _infer_card(self, comp: dict, ctx: Scope) -> Optional[dict]:
        """A basic Card's child tree as card fields, or ``None`` when it does not fit a card block."""
        child = self.components.get(str(comp.get("child")))
        if child is None:
            return None
        kids = [child] if child.get("component") != "Column" else [self.components.get(k) for k, _ in self.children_of(child, ctx)]
        if any(k is None for k in kids) or isinstance(child.get("children"), dict):
            return None
        spec = {"title": "", "subtitle": "", "body": "", "subtext": "", "hero": "", "hero_alt": "", "icon": "",
                "slack_icon": "", "actions": []}
        for k in kids:
            kind = k.get("component")
            if kind == "Text":
                t = self._str(k.get("text"), ctx)
                variant = k.get("variant") or ""
                if not spec["title"] and not spec["body"] and (variant in ("h1", "h2", "h3", "h4", "h5") or t.lstrip().startswith("#")):
                    spec["title"] = t.lstrip("# ").strip()
                elif variant == "caption":
                    if spec["subtext"]:
                        return None
                    spec["subtext"] = t
                elif not spec["body"]:
                    spec["body"] = t
                else:
                    return None
            elif kind == "Image" and not spec["hero"] and k.get("variant") not in ("icon", "avatar"):
                spec["hero"] = self._str(k.get("url"), ctx)
                spec["hero_alt"] = self._str(k.get("description"), ctx)
            elif kind == "Image" and k.get("variant") in ("icon", "avatar") and not spec["icon"]:
                spec["icon"] = self._str(k.get("url"), ctx)
            elif kind == "Row" and not spec["actions"]:
                ids = [kid for kid, _ in self.children_of(k, ctx)]
                if not ids or len(ids) > MAX_CARD_ACTIONS or any((self.components.get(i) or {}).get("component") != "Button" for i in ids):
                    return None
                spec["actions"] = ids
            elif kind == "Button" and len(spec["actions"]) < MAX_CARD_ACTIONS:
                spec["actions"].append(str(k.get("id")))
            else:
                return None
        if len(spec["title"]) > MAX_CARD_TITLE or len(spec["body"]) > MAX_CARD_BODY or len(spec["subtext"]) > MAX_CARD_BODY:
            return None
        if not (spec["title"] or spec["body"] or spec["hero"] or spec["actions"]):
            return None
        return spec

    def s_Carousel(self, cid, comp, ctx, depth, stack):
        """blocks/carousel-block: 1-10 card blocks scrolling horizontally (children: Cards)."""
        kids = self.children_of(comp, ctx)
        if len(kids) > MAX_CAROUSEL_CARDS:
            self.warnings.append(f"{cid}: carousel keeps the first {MAX_CAROUSEL_CARDS} cards")
            kids = kids[:MAX_CAROUSEL_CARDS]
        got = self._capture(kids, depth, stack)
        if self.mode == "message" and self._native(comp) and got and all(b.get("type") == "card" for b in got):
            self.blocks.append({"type": "carousel", "elements": got})
            return
        for b in got:
            if self.blocks and b.get("type") != "divider" and self.blocks[-1].get("type") != "divider":
                self.blocks.append({"type": "divider"})
            self.blocks.append(b)

    # Container / Layout --------------------------------------------------------------------
    def s_Container(self, cid, comp, ctx, depth, stack):
        """blocks/container-block: ``title`` (150), ``subtitle``, up to 10 child blocks, ``width``,
        collapsible / collapsed, header divider, icon. Children that a container cannot hold make it
        fall back to a bold title line plus the children."""
        title = self._str(comp.get("title"), ctx) if comp.get("title") is not None else self._a11y(comp, ctx)["label"]
        subtitle = self._str(comp.get("subtitle"), ctx) if comp.get("subtitle") is not None else ""
        if title:
            self.fallback.append(plain(title))
        self._layout_depth += 1
        try:
            got = self._capture(self.children_of(comp, ctx), depth, stack)
        finally:
            self._layout_depth -= 1
        fits = (title.strip() and got and len(got) <= MAX_CONTAINER_CHILDREN and self._layout_depth < 2
                and all(b.get("type") in CONTAINER_CHILDREN for b in got) and self._native(comp)
                and not self._in_attachment)
        if not fits:
            if title.strip():
                self.blocks.extend(section_blocks("*" + esc(plain(title)) + "*" + (f"\n{md_to_mrkdwn(subtitle)}" if subtitle else "")))
            self.blocks.extend(got)
            return
        block: Block = {"type": "container", "title": pt(title, MAX_CARD_TITLE), "child_blocks": got}
        if subtitle:
            block["subtitle"] = mrkdwn(md_to_mrkdwn(subtitle), MAX_CARD_TITLE)
        if comp.get("width") in ("narrow", "standard", "wide", "full"):
            block["width"] = comp["width"]
        if comp.get("collapsible") is True:
            block["is_collapsible"] = True
            if comp.get("collapsed") is True:
                block["default_collapsed"] = True
        elif comp.get("headerDivider") is True:
            block["has_header_divider"] = True
        icon = self._image_element(self._str(comp.get("iconUrl"), ctx), title) if comp.get("iconUrl") else None
        if icon:
            block["icon"] = icon
        self.blocks.append(block)

    def _layout_item(self, cid: str, item_comp: str, ctx: Scope, depth: int, stack: set) -> Optional[Block]:
        got = self._capture([(item_comp, ctx)], depth, stack)
        if len(got) == 1 and got[0].get("type") in LAYOUT_CHILDREN:
            return got[0]
        if 1 < len(got) <= MAX_CONTAINER_CHILDREN and got[0].get("type") == "header" and self._layout_depth <= 1 \
                and all(b.get("type") in CONTAINER_CHILDREN for b in got[1:]):
            # A Column with a heading: a container titled with it holds the rest.
            return {"type": "container", "title": got[0]["text"], "child_blocks": got[1:]}
        self._layout_overflow = got
        return None

    def _build_layout(self, cid: str, rows: list[list[dict]], ctx: Scope, depth: int, stack: set,
                      label: str = "", label_visible: bool = False, grid: str = "") -> bool:
        """Emit a ``layout`` block for ``rows`` of ``{"child", "width", "align"}`` items; ``False``
        (nothing emitted) when the content cannot be a layout here."""
        if self.safe or self._in_attachment or self._layout_depth >= 2 or not rows or len(rows) > MAX_LAYOUT_ROWS \
                or any(not r or len(r) > MAX_LAYOUT_ITEMS for r in rows):
            return False
        self._layout_depth += 1
        out_rows, flat = [], []
        ok = True
        try:
            for row in rows:
                items = []
                for it in row:
                    self._layout_overflow = None
                    block = self._layout_item(cid, str(it["child"]), ctx, depth, stack)
                    if block is None:
                        ok = False
                        flat.extend(self._layout_overflow or [])
                        continue
                    flat.append(block)
                    item: Block = {"block": block}
                    if it.get("width") in ("narrow", "wide"):
                        item["width"] = it["width"]
                    if it.get("align") in ("start", "center", "end"):
                        item["horizontal_alignment"] = it["align"]
                    items.append(item)
                heavy = [i for i in items if i["block"].get("type") in _WIDE]
                if len(heavy) > 1:
                    ok = False
                for i in items:
                    if i["block"].get("type") == "data_visualization" and len(items) > 1:
                        i["width"] = "wide"
                        for other in items:
                            if other is not i:
                                other["width"] = "narrow"
                if self.mode != "message" and any(i["block"].get("type") in ("card", "carousel", "data_table",
                                                                             "data_visualization", "table") for i in items):
                    ok = False
                out_rows.append({"items": items})
        finally:
            self._layout_depth -= 1
        if not ok:
            self.blocks.extend(flat)  # already rendered: keep it, top to bottom
            self.warnings.append(f"{cid}: content does not fit a Slack layout block; stacked vertically")
            return True
        block = {"type": "layout", "label": clip(plain(label) or "Layout", MAX_CARD_TITLE), "rows": out_rows}
        if label_visible and label:
            block["is_label_visible"] = True
        if grid in ("rows", "outer"):
            block["grid_lines"] = grid
        self.blocks.append(block)
        return True

    def s_Layout(self, cid, comp, ctx, depth, stack):
        """blocks/layout-block: up to 5 rows × 3 side-by-side items; item ``width`` narrow / standard /
        wide (1:2:3 share) and ``align`` start / center / end."""
        rows = []
        for row in comp.get("rows") or []:
            items = row.get("items") if isinstance(row, dict) else row
            rows.append([it if isinstance(it, dict) else {"child": it} for it in items or []
                         if (isinstance(it, dict) and it.get("child") is not None) or isinstance(it, str)])
        label = self._str(comp.get("label"), ctx) if comp.get("label") is not None else self._a11y(comp, ctx)["label"]
        if self._native(comp) and self._build_layout(cid, rows, ctx, depth, stack, label,
                                                     comp.get("labelVisible") is True, str(comp.get("gridLines") or "")):
            return
        if label and comp.get("labelVisible") is True:
            self.blocks.extend(section_blocks(f"*{esc(plain(label))}*"))
        for row in rows:
            for it in row:
                self.node(str(it["child"]), ctx, depth + 1, stack)

    def _row_layout(self, cid: str, comp: dict, kids: list, ctx: Scope, depth: int, stack: set) -> bool:
        """A Row as a real side-by-side layout (Slack catalog): ``weight`` -> item width, ``justify``
        -> horizontal alignment. Rows wrap every 3 items (up to 15)."""
        if len(kids) < 2 or len(kids) > MAX_LAYOUT_ROWS * MAX_LAYOUT_ITEMS or any(k[1] is not ctx for k in kids):
            return False
        weights = [(self.components.get(k) or {}).get("weight") for k, _ in kids]
        nums = [w for w in weights if isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0]
        lo, hi = (min(nums), max(nums)) if nums else (0, 0)
        justify = str(comp.get("justify") or "")
        items = []
        for i, (kid, _) in enumerate(kids):
            w = weights[i] if isinstance(weights[i], (int, float)) and not isinstance(weights[i], bool) else None
            width = "" if not nums or lo == hi or w is None else ("narrow" if w == lo else "wide" if w == hi else "")
            align = {"start": "start", "center": "center", "end": "end"}.get(justify, "")
            if justify == "spaceBetween" and len(kids) <= MAX_LAYOUT_ITEMS:
                align = "start" if i == 0 else "end" if i == len(kids) - 1 else "center"
            items.append({"child": kid, "width": width, "align": align})
        rows = [items[i:i + MAX_LAYOUT_ITEMS] for i in range(0, len(items), MAX_LAYOUT_ITEMS)]
        label = self._a11y(comp, ctx)["label"]
        return self._build_layout(cid, rows, ctx, depth, stack, label)

    # Table / DataTable / DataVisualization -------------------------------------------------
    def s_DataTable(self, cid, comp, ctx, depth, stack):
        """blocks/data-table-block: header row + up to 200 rows, ≤20 columns, ≤20,000 chars, ``page_size``
        1-100 (native pagination, sorting and filtering), ``row_header_column_index``, raw_text /
        raw_number / rich_text (links) cells and an ``action_cell`` button per row (``action``)."""
        columns = [c for c in comp.get("columns") or [] if isinstance(c, dict)][:MAX_TABLE_COLUMNS - (1 if comp.get("action") else 0)]
        caption = self._str(comp.get("caption"), ctx) if comp.get("caption") is not None else self._a11y(comp, ctx)["label"]
        rows_path = self._bound_path(comp.get("rows"), ctx)
        rows = self._resolve_list(comp.get("rows"), ctx)
        header = [plain(self._str(c.get("label", c.get("header")), ctx)) or " " for c in columns]
        self._fallback(comp, ctx, caption or " | ".join(header))
        native = self.mode == "message" and self._native(comp)
        if not native:
            body = [[to_text(self._cell_value(r, c, i)) for i, c in enumerate(columns)] for r in rows[: 99]]
            return self._table(header, body, [str(c.get("align") or "left") for c in columns])
        if len(rows) > MAX_DATA_TABLE_ROWS - 1:
            self.warnings.append(f"{cid}: data table cut to {MAX_DATA_TABLE_ROWS - 1} rows")
            rows = rows[: MAX_DATA_TABLE_ROWS - 1]
        action_label = plain(self._str(comp.get("actionLabel"), ctx)) if comp.get("actionLabel") is not None else "Open"
        out_rows = [[{"type": "raw_text", "text": h} for h in header]]
        if comp.get("action") and self.interactive:
            out_rows[0].append({"type": "raw_text", "text": plain(self._str(comp.get("actionColumn"), ctx)) or " "
                                if comp.get("actionColumn") is not None else " "})
        chars = sum(len(h) for h in header)
        for ri, row in enumerate(rows):
            cells = [self._dt_cell(self._cell_value(row, c, ci), c) for ci, c in enumerate(columns)]
            if comp.get("action") and self.interactive:
                scope = f"{rows_path.rstrip('/')}/{ri}" if rows_path else ctx.path
                extra = {"rowIndex": ri} if rows_path else {"rowIndex": ri, "row": row}
                btn = self._event_button(cid, comp, ctx, action_label, suffix=f":r{ri}", extra=extra, scope=scope,
                                         style=comp.get("actionStyle"))
                cells.append({"type": "action_cell", "element": btn, "fallback": {"type": "raw_text", "text": action_label or " "}})
            row_chars = sum(len(c.get("text") or "") for c in cells if c.get("type") != "action_cell") + \
                (len(action_label) if comp.get("action") else 0)
            if chars + row_chars + self._dt_chars > MAX_DATA_TABLE_CHARS:
                self.warnings.append(f"{cid}: data table cut at row {ri} (20,000 character limit)")
                break
            chars += row_chars
            out_rows.append(cells)
        if len(out_rows) < 2:
            out_rows.append([{"type": "raw_text", "text": "—"} for _ in out_rows[0]])
        self._dt_chars += chars
        block: Block = {"type": "data_table", "caption": clip(plain(caption) or "Table", 3000), "rows": out_rows}
        size = comp.get("pageSize")
        if isinstance(size, int) and not isinstance(size, bool):
            block["page_size"] = max(1, min(100, size))
        rh = comp.get("rowHeaderColumn")
        if isinstance(rh, int) and not isinstance(rh, bool) and 0 <= rh < len(columns):
            block["row_header_column_index"] = rh
        self.blocks.append(block)

    def _cell_value(self, row: Any, col: dict, index: int) -> Any:
        if isinstance(row, dict):
            return row.get(str(col.get("key") or ""))
        if isinstance(row, list):
            return row[index] if index < len(row) else ""
        return row if index == 0 else ""

    def _dt_cell(self, value: Any, col: dict) -> Block:
        if isinstance(value, dict) and is_http_url(str(value.get("url") or "")):
            return {"type": "rich_text", "elements": [{"type": "rich_text_section", "elements": [
                {"type": "link", "url": clip(str(value["url"]), MAX_URL), "text": to_text(value.get("text")) or str(value["url"])}]}]}
        if (col.get("type") == "number" or isinstance(value, (int, float))) and not isinstance(value, bool):
            try:
                num = float(value) if not isinstance(value, (int, float)) else value
                return {"type": "raw_number", "value": num, "text": to_text(value) or " "}
            except (TypeError, ValueError):
                pass
        return {"type": "raw_text", "text": to_text(value) or " "}

    def s_DataVisualization(self, cid, comp, ctx, depth, stack):
        """blocks/data-visualization-block: ``pie`` (1-12 segments > 0) or ``bar`` / ``area`` / ``line``
        (1-12 uniquely named series, one point per category, 1-20 categories); title ≤50, labels ≤20;
        at most 2 per message. Anything else falls back to a text chart."""
        title = self._str(comp.get("title"), ctx)
        kind = str(comp.get("chartType") or "bar")
        self._fallback(comp, ctx, title)
        chart, problem = self._chart(cid, comp, ctx, kind)
        if chart is not None and self.mode == "message" and self._native(comp) and self._charts < MAX_CHARTS:
            self._charts += 1
            if len(title) > MAX_CHART_TITLE:
                self.warnings.append(f"{cid}: chart title cut to {MAX_CHART_TITLE} chars")
            self.blocks.append({"type": "data_visualization", "title": clip(plain(title) or "Chart", MAX_CHART_TITLE),
                                "chart": chart})
            return
        if problem:
            self.warnings.append(f"{cid}: {problem}; rendered as a text chart")
        elif self._charts >= MAX_CHARTS and self.mode == "message" and self._native(comp):
            self.warnings.append(f"{cid}: more than {MAX_CHARTS} charts in one message; rendered as a text chart")
        self._text_chart(title, kind, comp, ctx)

    def _chart(self, cid: str, comp: dict, ctx: Scope, kind: str) -> tuple[Optional[dict], str]:
        if kind == "pie":
            segs = []
            for s in self._resolve_list(comp.get("segments"), ctx):
                if not isinstance(s, dict) or not isinstance(s.get("value"), (int, float)) or isinstance(s.get("value"), bool):
                    return None, "pie segments need {label, value}"
                if s["value"] <= 0:
                    continue
                segs.append({"label": clip(plain(to_text(s.get("label"))) or "?", MAX_CHART_LABEL), "value": s["value"]})
            if not 1 <= len(segs) <= MAX_CHART_SERIES:
                return None, f"a pie chart needs 1-{MAX_CHART_SERIES} segments with a value above 0"
            return {"type": "pie", "segments": segs}, ""
        if kind not in ("bar", "area", "line"):
            return None, f"unknown chartType {kind!r}"
        cats = [clip(plain(to_text(c)), MAX_CHART_LABEL) for c in self._resolve_list(comp.get("categories"), ctx)]
        series_in = self._resolve_list(comp.get("series"), ctx)
        if not 1 <= len(cats) <= MAX_CHART_POINTS or len(set(cats)) != len(cats):
            return None, f"a {kind} chart needs 1-{MAX_CHART_POINTS} distinct categories"
        if not 1 <= len(series_in) <= MAX_CHART_SERIES:
            return None, f"a {kind} chart needs 1-{MAX_CHART_SERIES} series"
        series, names = [], set()
        for s in series_in:
            if not isinstance(s, dict):
                return None, "each series needs {name, data}"
            name = clip(plain(to_text(s.get("name"))) or f"Series {len(series) + 1}", MAX_CHART_LABEL)
            if name in names:
                return None, "series names must be unique"
            names.add(name)
            data = s.get("data") if isinstance(s.get("data"), list) else []
            if data and all(isinstance(d, dict) for d in data):
                by = {clip(plain(to_text(d.get("label"))), MAX_CHART_LABEL): d.get("value") for d in data}
                values = [by.get(c) for c in cats]
            else:
                values = list(data)
            if len(values) != len(cats) or any(not isinstance(v, (int, float)) or isinstance(v, bool) for v in values):
                return None, f"series {name!r} needs one number per category"
            series.append({"name": name, "data": [{"label": c, "value": v} for c, v in zip(cats, values)]})
        axis: Block = {"categories": cats}
        for key, slack in (("xLabel", "x_label"), ("yLabel", "y_label")):
            if comp.get(key) is not None:
                axis[slack] = clip(plain(self._str(comp.get(key), ctx)), MAX_CHART_TITLE)
        return {"type": kind, "series": series, "axis_config": axis}, ""

    def _text_chart(self, title: str, kind: str, comp: dict, ctx: Scope) -> None:
        if kind == "pie":
            rows = [(to_text(s.get("label")), s.get("value")) for s in self._resolve_list(comp.get("segments"), ctx)
                    if isinstance(s, dict) and isinstance(s.get("value"), (int, float))]
        else:
            cats = [to_text(c) for c in self._resolve_list(comp.get("categories"), ctx)]
            series = [s for s in self._resolve_list(comp.get("series"), ctx) if isinstance(s, dict)]
            if len(series) != 1:
                header = ["", *[to_text(s.get("name")) for s in series]]
                body = []
                for i, c in enumerate(cats):
                    row = [c]
                    for s in series:
                        data = s.get("data") or []
                        v = data[i] if i < len(data) else ""
                        row.append(to_text(v.get("value") if isinstance(v, dict) else v))
                    body.append(row)
                if title:
                    self.blocks.extend(section_blocks(f"*{esc(plain(title))}*"))
                return self._table(header, body, ["left"] + ["right"] * len(series))
            data = series[0].get("data") or []
            rows = [(c, (data[i].get("value") if isinstance(data[i], dict) else data[i]) if i < len(data) else None)
                    for i, c in enumerate(cats)]
        nums = [v for _, v in rows if isinstance(v, (int, float)) and not isinstance(v, bool)]
        top = max([abs(v) for v in nums] or [1]) or 1
        width = max([len(lbl) for lbl, _ in rows] or [1])
        lines = [f"{clip(lbl, 20).ljust(min(width, 20))} {'█' * max(1, round(12 * abs(v) / top)) if isinstance(v, (int, float)) else ''} {to_text(v)}"
                 for lbl, v in rows]
        self.blocks.extend(section_blocks((f"*{esc(plain(title))}*\n" if title else "") + "```\n" + "\n".join(lines) + "\n```"))

    def s_MarketSnapshot(self, cid, comp, ctx, depth, stack):
        """A2UI Composer Slack sample ``MarketSnapshot`` (compatibility): headline, summary, a sourced
        price table, why it matters and the search time."""
        headline = self._str(comp.get("headline"), ctx)
        self._fallback(comp, ctx, headline)
        self.blocks.append({"type": "header", "text": pt(headline, MAX_HEADER_TEXT)})
        if comp.get("summary") is not None:
            self.blocks.extend(section_blocks(md_to_mrkdwn(self._str(comp.get("summary"), ctx))))
        markets = [m for m in self._resolve_list(comp.get("markets"), ctx) if isinstance(m, dict)]
        header = ["Market", "Price", "Change", "Source"]
        body = [[to_text(m.get("name")), to_text(m.get("price")), to_text(m.get("change")), to_text(m.get("sourceName"))]
                for m in markets]
        self._table(header, body, ["left", "right", "right", "left"])
        links = [f"<{m['sourceUrl']}|{esc(to_text(m.get('sourceName')) or 'source')}>" for m in markets
                 if is_http_url(str(m.get("sourceUrl") or ""))]
        if links:
            self.blocks.append({"type": "context", "elements": [mrkdwn("Sources: " + " · ".join(links))]})
        if comp.get("whyItMatters") is not None:
            self.blocks.extend(section_blocks("*Why it matters:* " + md_to_mrkdwn(self._str(comp.get("whyItMatters"), ctx))))
        if comp.get("searchedAt") is not None:
            self.blocks.append({"type": "context", "elements": [mrkdwn("Searched " + esc(self._str(comp.get("searchedAt"), ctx)))]})

    # Context actions -------------------------------------------------------------------------
    def _feedback_element(self, cid: str, comp: dict, ctx: Scope) -> Block:
        """block-elements/feedback-buttons-element: positive / negative buttons (75 chars, value 2000)."""
        inst = self._inst(cid, ctx)
        aid = self._uid(safe_id(BUTTON_ACTION, inst))
        self.buttons[aid] = {"component": cid, "scope": ctx.path}
        pos = self._str(comp.get("positiveLabel"), ctx) if comp.get("positiveLabel") is not None else "👍"
        neg = self._str(comp.get("negativeLabel"), ctx) if comp.get("negativeLabel") is not None else "👎"
        el: Block = {"type": "feedback_buttons", "action_id": aid,
                     "positive_button": {"text": pt(pos), "value": self._btn_value(cid, ctx.path, f="positive")},
                     "negative_button": {"text": pt(neg), "value": self._btn_value(cid, ctx.path, f="negative")}}
        a11y = self._a11y(comp, ctx)
        if a11y["label"]:
            el["positive_button"]["accessibility_label"] = clip(a11y["label"] + " (positive)", MAX_PLAIN_LABEL)
            el["negative_button"]["accessibility_label"] = clip(a11y["label"] + " (negative)", MAX_PLAIN_LABEL)
        return el

    def _icon_button_element(self, cid: str, comp: dict, ctx: Scope) -> Block:
        """block-elements/icon-button-element (``trash`` is the only icon Slack offers)."""
        inst = self._inst(cid, ctx)
        aid = self._uid(safe_id(BUTTON_ACTION, inst))
        self.buttons[aid] = {"component": cid, "scope": ctx.path}
        label = self._str(comp.get("label"), ctx) if comp.get("label") is not None else "Delete"
        el: Block = {"type": "icon_button", "icon": "trash", "text": pt(label), "action_id": aid,
                     "value": self._btn_value(cid, ctx.path)}
        conf = self._confirm(comp.get("confirm"), ctx)
        if conf:
            el["confirm"] = conf
        if isinstance(comp.get("visibleTo"), list) and comp["visibleTo"]:
            el["visible_to_user_ids"] = [str(u) for u in comp["visibleTo"]]
        return el

    def s_ContextActions(self, cid, comp, ctx, depth, stack):
        """blocks/context-actions-block: up to 5 feedback-button / icon-button elements."""
        if not self.interactive:
            return
        elements = []
        for kid, kctx in self.children_of(comp, ctx):
            c = self.components.get(kid) or {}
            if c.get("component") == "FeedbackButtons":
                elements.append(self._feedback_element(kid, c, kctx))
            elif c.get("component") == "IconButton":
                elements.append(self._icon_button_element(kid, c, kctx))
            else:
                self.warnings.append(f"{cid}: ContextActions holds FeedbackButtons and IconButton only")
        if len(elements) > MAX_CONTEXT_ACTIONS:
            self.warnings.append(f"{cid}: context actions cut to {MAX_CONTEXT_ACTIONS}")
        self._emit_context_actions(comp, elements[:MAX_CONTEXT_ACTIONS])

    def _emit_context_actions(self, comp: dict, elements: list[Block]) -> None:
        if not elements:
            return
        if self.mode == "message" and self._native(comp):
            self.blocks.append({"type": "context_actions", "elements": elements})
            return
        # Fallback: ordinary buttons (feedback as 👍 / 👎, icon buttons as danger buttons).
        buttons = []
        for el in elements:
            if el["type"] == "feedback_buttons":
                for side in ("positive_button", "negative_button"):
                    b = el[side]
                    aid = self._uid(el["action_id"] + (":p" if side.startswith("pos") else ":n"))
                    self.buttons[aid] = self.buttons.get(el["action_id"], {})
                    buttons.append({"type": "button", "action_id": aid, "text": b["text"], "value": b["value"]})
            else:
                b = {"type": "button", "action_id": el["action_id"], "text": el["text"], "value": el["value"], "style": "danger"}
                if el.get("confirm"):
                    b["confirm"] = el["confirm"]
                buttons.append(b)
        self.blocks.append({"type": "actions", "elements": buttons, "_merge": True})

    def s_FeedbackButtons(self, cid, comp, ctx, depth, stack):
        if self.interactive:
            self._emit_context_actions(comp, [self._feedback_element(cid, comp, ctx)])

    def s_IconButton(self, cid, comp, ctx, depth, stack):
        if self.interactive:
            self._emit_context_actions(comp, [self._icon_button_element(cid, comp, ctx)])

    # Overflow / WorkflowButton ------------------------------------------------------------------
    def s_Overflow(self, cid, comp, ctx, depth, stack):
        """block-elements/overflow-menu-element: 2-5 options, each a Button (pressing one is handled
        exactly like pressing that Button). Option values are ≤150 chars."""
        if not self.interactive:
            return
        kids = [(k, c) for k, c in self.children_of(comp, ctx) if (self.components.get(k) or {}).get("component") == "Button"]
        if len(kids) > MAX_OVERFLOW_OPTIONS:
            self.warnings.append(f"{cid}: overflow keeps the first {MAX_OVERFLOW_OPTIONS} options")
        kids = kids[:MAX_OVERFLOW_OPTIONS]
        options = []
        for kid, kctx in kids:
            label = plain(self._label_of(self.components[kid], kctx)) or kid
            value = json.dumps({"c": kid, "p": kctx.path}, separators=(",", ":"))
            if len(value) > MAX_OPTION_VALUE:
                value = json.dumps({"c": kid}, separators=(",", ":"))[:MAX_OPTION_VALUE]
            options.append({"text": pt(label), "value": value})
            self.fallback.append(f"[{label}]")
        if len(options) < 2:
            self.warnings.append(f"{cid}: an overflow menu needs 2-5 Button children")
            return
        aid = self._uid(safe_id(BUTTON_ACTION + "ovf:", self._inst(cid, ctx)))
        self.buttons[aid] = {"component": "", "scope": ctx.path}
        menu: Block = {"type": "overflow", "action_id": aid, "options": options}
        conf = self._confirm(comp.get("confirm"), ctx)
        if conf:
            menu["confirm"] = conf
        self.blocks.append({"type": "actions", "elements": [menu], "_merge": True})

    def s_WorkflowButton(self, cid, comp, ctx, depth, stack):
        """block-elements/workflow-button-element + composition-objects/trigger-object: runs a Workflow
        Builder link trigger (``url``) with customizable ``inputs``. Slack runs the workflow; nothing
        is sent to the agent."""
        label = self._str(comp.get("label"), ctx) or "Run workflow"
        url = self._str(comp.get("url"), ctx)
        self.fallback.append(f"[{plain(label)}]")
        if not self.interactive:
            return
        if not url.startswith("https://"):
            self._context(f"⚠️ `{esc(cid)}`: a workflow button needs a link trigger URL")
            return
        aid = self._uid(safe_id(WORKFLOW_ACTION, self._inst(cid, ctx)))
        style = comp.get("variant") if comp.get("variant") in ("primary", "danger") else None
        if self.safe or not is_workflow_trigger_url(url):
            # Slack validates trigger URLs when the message is posted and rejects the whole message
            # for an unknown one; conservative renders never risk it. A link button keeps the URL
            # reachable (the a2ui:wf: action id is acked and ignored, like the workflow button).
            if not self.safe:
                self.warnings.append(f"{cid}: url is not a Workflow Builder link trigger "
                                     "(https://slack.com/shortcuts/Ft…/…); rendered as a link button")
            link: Block = {"type": "button", "text": pt(label), "action_id": aid, "url": clip(url, MAX_URL)}
            if style:
                link["style"] = style
            self.blocks.append({"type": "actions", "elements": [link], "_merge": True})
            return
        trigger: Block = {"url": clip(url, MAX_URL)}
        params = [{"name": str(p.get("name")), "value": to_text(self.ev.resolve(p.get("value"), ctx))}
                  for p in comp.get("inputs") or [] if isinstance(p, dict) and p.get("name")]
        if params:
            trigger["customizable_input_parameters"] = params
        el: Block = {"type": "workflow_button", "text": pt(label), "action_id": aid, "workflow": {"trigger": trigger}}
        if style:
            el["style"] = style
        self.blocks.append({"type": "actions", "elements": [el], "_merge": True})

    # Select / FileInput ---------------------------------------------------------------------------
    def s_Select(self, cid, comp, ctx, depth, stack):
        """block-elements/select-menu-element and multi-select-menu-element: ``kind`` static / external /
        users / conversations / channels, ``multi``, initial values from the bound ``value``,
        ``optionGroups`` (composition-objects/option-group-object), conversation ``filter``
        (composition-objects/conversation-filter-object), ``maxSelected``, ``minQueryLength``,
        ``confirm``."""
        kind = str(comp.get("kind") or "static")
        if kind not in _SELECT_KINDS:
            kind = "static"
        multi = comp.get("multi") is True
        label = self._str(comp.get("label"), ctx) if comp.get("label") is not None else cid
        value = self._own(comp.get("value"), ctx)
        values = [to_text(v) for v in value] if isinstance(value, list) else ([to_text(value)] if value not in (None, "") else [])
        self.fallback.append(plain(label))
        el: Block = {"type": ("multi_" if multi else "") + _SELECT_KINDS[kind]}
        ph = self._str(comp.get("placeholder"), ctx) if comp.get("placeholder") is not None else "Select…"
        el["placeholder"] = pt(ph, MAX_PLACEHOLDER)
        options, groups = self._select_options(comp, ctx)
        if kind == "static":
            if groups:
                el["option_groups"] = groups
            else:
                if not options:
                    self._context(f"⚠️ `{esc(cid)}`: no options")
                    return
                el["options"] = options
        if kind in ("static", "external"):
            pool = options + [o for g in groups for o in g["options"]]
            picked = [o for o in pool if o["value"] in values]
            if kind == "external":
                picked = picked or [{"text": pt(v), "value": clip(v, MAX_OPTION_VALUE)} for v in values]
                if isinstance(comp.get("minQueryLength"), int):
                    el["min_query_length"] = max(0, comp["minQueryLength"])
            if picked:
                if multi:
                    el["initial_options"] = picked
                else:
                    el["initial_option"] = picked[0]
        else:
            single = {"users": "initial_user", "conversations": "initial_conversation", "channels": "initial_channel"}[kind]
            if values:
                if multi:
                    el[single + "s"] = values
                else:
                    el[single] = values[0]
            if kind == "conversations":
                flt = comp.get("filter") if isinstance(comp.get("filter"), dict) else {}
                f: Block = {}
                inc = [x for x in flt.get("include") or [] if x in ("im", "mpim", "private", "public")]
                if inc:
                    f["include"] = inc
                if flt.get("excludeBotUsers") is True:
                    f["exclude_bot_users"] = True
                if flt.get("excludeExternalSharedChannels") is True:
                    f["exclude_external_shared_channels"] = True
                if f:
                    el["filter"] = f
                if comp.get("defaultToCurrentConversation") is True and not values:
                    el["default_to_current_conversation"] = True
        if multi and isinstance(comp.get("maxSelected"), int) and comp["maxSelected"] >= 1:
            el["max_selected_items"] = comp["maxSelected"]
        conf = self._confirm(comp.get("confirm"), ctx)
        if conf:
            el["confirm"] = conf
        state_kind = {"static": "option", "external": "option", "users": "user", "conversations": "conversation",
                      "channels": "channel"}[kind] + ("s" if multi else "")
        readonly = ", ".join(values) or "—"
        self._input(cid, comp, ctx, label, el, state_kind, optional=comp.get("required") is not True,
                    readonly_text=readonly)

    def _select_options(self, comp: dict, ctx: Scope) -> tuple[list[Block], list[Block]]:
        """composition-objects/option-object (text 75, value 150) and option groups (≤100 each)."""
        def opts(raw: Any) -> list[Block]:
            out, seen = [], set()
            for o in raw if isinstance(raw, list) else []:
                if isinstance(o, (str, int, float)):
                    o = {"label": str(o), "value": str(o)}
                if not isinstance(o, dict):
                    continue
                value = clip(to_text(self.ev.resolve(o.get("value"), ctx)), MAX_OPTION_VALUE)
                if value in seen:
                    continue
                seen.add(value)
                opt: Block = {"text": pt(self._str(o.get("label"), ctx) or value), "value": value or " "}
                if o.get("description") is not None:
                    opt["description"] = pt(self._str(o.get("description"), ctx))
                out.append(opt)
            return out[:MAX_SELECT_OPTIONS]

        raw = self.ev.resolve(comp.get("options"), ctx) if comp.get("options") is not None else []
        groups = []
        for g in comp.get("optionGroups") or []:
            if isinstance(g, dict):
                go = opts(self.ev.resolve(g.get("options"), ctx))
                if go:
                    groups.append({"label": pt(self._str(g.get("label"), ctx) or "Options"), "options": go})
        return opts(raw), groups[:MAX_SELECT_OPTIONS]

    def s_FileInput(self, cid, comp, ctx, depth, stack):
        """block-elements/file-input-element (modals; ``files:read`` scope): ``filetypes``, ``maxFiles``
        1-10. Submitted files land in the bound path as ``[{id, name, mimetype, url}]``."""
        label = self._str(comp.get("label"), ctx) if comp.get("label") is not None else "Files"
        self.fallback.append(plain(label))
        if self.mode != "modal":
            self._context(f"📎 *{esc(plain(label))}*: file upload works in a dialog (put it inside a Modal)")
            return
        el: Block = {"type": "file_input"}
        types = [str(t).lstrip(".") for t in comp.get("filetypes") or [] if isinstance(t, str)]
        if types:
            el["filetypes"] = types
        if isinstance(comp.get("maxFiles"), int):
            el["max_files"] = max(1, min(MAX_FILE_INPUT_FILES, comp["maxFiles"]))
        self._input(cid, comp, ctx, label, el, "files", optional=comp.get("required") is not True)

    # Image / Video / File ----------------------------------------------------------------------------
    def s_Video(self, cid, comp, ctx, depth, stack):
        """blocks/video-block: needs ``links.embed:write`` and a ``video_url`` on the app's unfurl
        domains, so it is opt-in (``embed: true``); otherwise a link with the thumbnail."""
        url = self._str(comp.get("url"), ctx)
        poster = self._str(comp.get("posterUrl"), ctx)
        title = self._str(comp.get("title"), ctx) if comp.get("title") is not None else (self._a11y(comp, ctx)["label"] or "Video")
        self._fallback(comp, ctx, title)
        if comp.get("embed") is True and url.startswith("https://") and is_http_url(poster) and not self.safe:
            block: Block = {"type": "video", "video_url": clip(url, MAX_URL), "thumbnail_url": clip(poster, MAX_URL),
                            "alt_text": clip(self._a11y(comp, ctx)["description"] or title, MAX_ALT_TEXT),
                            "title": pt(title, 199)}
            title_url = self._str(comp.get("titleUrl"), ctx) if comp.get("titleUrl") is not None else ""
            if title_url.startswith("https://"):
                block["title_url"] = clip(title_url, MAX_URL)
            if comp.get("description") is not None:
                block["description"] = pt(self._str(comp.get("description"), ctx), 199)
            for key, slack, limit in (("providerName", "provider_name", 100), ("authorName", "author_name", 49),
                                      ("providerIconUrl", "provider_icon_url", MAX_URL)):
                if comp.get(key) is not None:
                    block[slack] = clip(self._str(comp.get(key), ctx), limit)
            self.blocks.append(block)
            return
        text = f"🎬 <{url}|{esc(plain(title))}>" if is_http_url(url) else f"🎬 {esc(plain(title))}"
        sec: Block = {"type": "section", "text": mrkdwn(text)}
        if is_http_url(poster):
            sec["accessory"] = {"type": "image", "image_url": clip(poster, MAX_URL), "alt_text": clip(title, MAX_ALT_TEXT)}
        self.blocks.append(sec)

    def s_File(self, cid, comp, ctx, depth, stack):
        """blocks/file-block cannot be posted by apps ("You can't add this block to app surfaces
        directly"), so a File is a link line."""
        url = self._str(comp.get("url"), ctx)
        name = self._str(comp.get("name"), ctx) if comp.get("name") is not None else "file"
        self._fallback(comp, ctx, name)
        self.blocks.extend(section_blocks(f"📎 <{url}|{esc(plain(name))}>" if is_http_url(url) else f"📎 {esc(plain(name))}"))

    # TaskCard / Plan -----------------------------------------------------------------------------------
    def _task(self, comp: dict, ctx: Scope, index: int) -> dict:
        """A task object (blocks/task-card-block fields; ``pending`` is stream-only)."""
        status = str(self._str(comp.get("status"), ctx) or "in_progress")
        if status not in _TASK_ICON:
            status = "in_progress"
        task: dict = {"task_id": clip(self._str(comp.get("taskId"), ctx) if comp.get("taskId") is not None
                                      else str(comp.get("id") or f"task_{index}"), 255),
                      "title": clip(plain(self._str(comp.get("title"), ctx)) or "Task", 255), "status": status}
        for key in ("details", "output"):
            rich = self._rich(comp.get(key), ctx) if comp.get(key) is not None else None
            if rich:
                task[key] = rich
        sources = []
        for s in self._resolve_list(comp.get("sources"), ctx)[:MAX_TASK_SOURCES]:
            if isinstance(s, str) and is_http_url(s):
                s = {"url": s}
            if isinstance(s, dict) and is_http_url(str(s.get("url") or "")):
                sources.append({"type": "url", "url": clip(str(s["url"]), MAX_URL),
                                "text": clip(to_text(s.get("text")) or str(s["url"]), 150)})
        if sources:
            task["sources"] = sources
        if comp.get("hideTitle") is True:
            task["hide_title"] = True
        return task

    def _task_block(self, task: dict) -> dict:
        out = dict(task)
        if out["status"] == "pending":
            out["status"] = "in_progress"   # blocks take in_progress / complete / error
        return out

    def _task_fallback(self, task: dict) -> None:
        lines = [f"{_TASK_ICON[task['status']]} *{esc(task['title'])}*"]
        for key in ("details", "output"):
            if task.get(key):
                lines.append(esc(richtext.plain_text(task[key])))
        self.blocks.extend(section_blocks("\n".join(lines)))
        if task.get("sources"):
            links = " · ".join(f"<{s['url']}|{esc(s['text'])}>" for s in task["sources"][:10])
            self.blocks.append({"type": "context", "elements": [mrkdwn(links)]})

    def s_TaskCard(self, cid, comp, ctx, depth, stack):
        """blocks/task-card-block: ``taskId``, ``title``, ``status`` (in_progress / complete / error),
        ``details`` / ``output`` (rich text), URL ``sources``, ``hideTitle``. As the surface root it
        streams through ``chat.startStream`` (timeline mode) when the client supports it."""
        task = self._task(comp, ctx, 0)
        self._fallback(comp, ctx, f"{task['title']} ({task['status']})")
        if depth == 0 and self._ext(comp).get("stream") is not False:
            self.stream = {"mode": "timeline", "title": "", "tasks": [task]}
        if self.mode == "message" and self._native(comp):
            self.blocks.append({"type": "task_card", **self._task_block(task)})
        else:
            self._task_fallback(task)

    def s_Plan(self, cid, comp, ctx, depth, stack):
        """blocks/plan-block: ``title`` and up to 50 tasks (children TaskCards, or ``tasks`` bound to a
        list of ``{taskId, title, status, details, output, sources}``). As the surface root it
        streams through ``chat.startStream`` (plan mode) when the client supports it."""
        title = self._str(comp.get("title"), ctx)
        tasks = []
        if comp.get("tasks") is not None:
            for i, t in enumerate(self._resolve_list(comp.get("tasks"), ctx)):
                if isinstance(t, dict):
                    tasks.append(self._task({"id": f"task_{i}", **t}, ctx, i))
        for i, (kid, kctx) in enumerate(self.children_of(comp, ctx)):
            c = self.components.get(kid) or {}
            if c.get("component") == "TaskCard":
                tasks.append(self._task(c, kctx, len(tasks)))
        seen, unique = set(), []
        for t in tasks:
            if t["task_id"] in seen:
                t["task_id"] = f"{t['task_id']}_{len(unique)}"
            seen.add(t["task_id"])
            unique.append(t)
        if len(unique) > MAX_PLAN_TASKS:
            self.warnings.append(f"{cid}: plan keeps the first {MAX_PLAN_TASKS} tasks")
        tasks = unique[:MAX_PLAN_TASKS]
        done = sum(1 for t in tasks if t["status"] == "complete")
        self._fallback(comp, ctx, f"{title} ({done}/{len(tasks)})")
        if depth == 0 and self._ext(comp).get("stream") is not False:
            self.stream = {"mode": "plan", "title": plain(title), "tasks": tasks}
        if self.mode == "message" and self._native(comp):
            self.blocks.append({"type": "plan", "title": clip(plain(title) or "Plan", 255),
                                "tasks": [self._task_block(t) for t in tasks]})
            return
        if title:
            self.blocks.extend(section_blocks(f"*{esc(plain(title))}*"))
        for t in tasks:
            self._task_fallback(t)

    # AuthProvider ------------------------------------------------------------------------------------
    def s_AuthProvider(self, cid, comp, ctx, depth, stack):
        """blocks/auth-provider-block (modals and App Home): ``value``, ``name`` (75), ``connected``,
        ``description`` (150), ``iconUrl``, ``authUrl`` / ``disconnectUrl`` (need the app manifest's
        ``features.user_connections``), ``identity`` / ``context`` (75). Clicks arrive with the fixed
        action ids ``auth_provider_connect`` / ``auth_provider_disconnect`` and become the
        component's ``action`` with ``{provider, op}`` in the context."""
        value = clip(self._str(comp.get("value"), ctx) or cid, MAX_OPTION_VALUE)
        name = self._str(comp.get("name"), ctx) or value
        connected = to_bool(self.ev.resolve(comp.get("connected"), ctx))
        identity = self._str(comp.get("identity"), ctx) if comp.get("identity") is not None else ""
        self._fallback(comp, ctx, f"{name}: {'connected' if connected else 'not connected'}")
        self.auth[value] = {"component": cid, "scope": ctx.path}
        if self.mode in ("modal", "home") and not self.safe:
            block: Block = {"type": "auth_provider", "value": value, "name": pt(name, MAX_PLAIN_LABEL),
                            "is_connected": connected}
            if comp.get("description") is not None:
                block["description"] = pt(self._str(comp.get("description"), ctx), MAX_CARD_TITLE)
            for key, slack in (("iconUrl", "icon_url"), ("authUrl", "auth_url"), ("disconnectUrl", "disconnect_url")):
                url = self._str(comp.get(key), ctx) if comp.get(key) is not None else ""
                if url.startswith("https://") or url.startswith("http://localhost"):
                    block[slack] = clip(url, MAX_URL)
            if identity:
                block["connected_identity"] = pt(identity, MAX_PLAIN_LABEL)
            if comp.get("context") is not None:
                block["connected_context"] = pt(self._str(comp.get("context"), ctx), MAX_PLAIN_LABEL)
            self.blocks.append(block)
            return
        state = f"connected as *{esc(identity)}*" if connected and identity else ("connected" if connected else "not connected")
        self.blocks.extend(section_blocks(f"🔌 *{esc(plain(name))}* — {state}"))
        if self.interactive and comp.get("action") is not None:
            btn = self._event_button(cid, comp, ctx, "Disconnect" if connected else "Connect",
                                     extra={"provider": value, "op": "disconnect" if connected else "connect"},
                                     style=None if connected else "primary")
            self.blocks.append({"type": "actions", "elements": [btn], "_merge": True})


__all__ = ["SlackBlocksMixin", "block_weight", "has_interactive", "LAYOUT_CHILDREN", "CONTAINER_CHILDREN",
           "WORKFLOW_ACTION", "DOCS", "SLACK_ICONS"]
_unused = (BLOCK_PREFIX, INPUT_ACTION, MAX_INPUT_LABEL)
