"""Markdown (plus Slack mention syntax) -> a Block Kit ``rich_text`` object. Pure.

Doc: https://docs.slack.dev/reference/block-kit/blocks/rich-text-block and the rich text element
pages under https://docs.slack.dev/reference/block-kit/block-elements/ (rich-text-section,
rich-text-list, rich-text-quote, rich-text-preformatted, text, link, emoji, user, usergroup,
channel, broadcast, date, color).

Block level: paragraphs, ``-``/``*``/``+`` and ``1.`` lists (nested by two-space indents, ordered
lists keep their start number as ``offset``), ``>`` quotes, fenced code blocks (language kept).
Inline: ``**bold**`` / ``__bold__``, ``*italic*`` / ``_italic_``, ``~~strike~~``, ``\\`code\\```,
``[text](url)``, ``<url|text>``, bare ``https://`` links, ``:emoji:``, ``<@U123>`` users,
``<#C123>`` channels, ``<!subteam^S123>`` user groups, ``<!here>`` / ``<!channel>`` /
``<!everyone>``, ``<!date^1700000000^{date_short}|fallback>`` dates (optionally ``^url``) and
``#rrggbb`` colours written as ``<color:#ff0000>``.
"""
from __future__ import annotations

import re
from typing import Any

Element = dict[str, Any]

ALLOWED_INLINE = frozenset({"text", "link", "emoji", "user", "usergroup", "channel", "broadcast", "date", "color",
                            "team"})
ALLOWED_BLOCK = frozenset({"rich_text_section", "rich_text_list", "rich_text_quote", "rich_text_preformatted"})

_LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_FENCE = re.compile(r"^\s*```\s*([\w+#.-]*)\s*$")
_INLINE = re.compile(
    r"(?P<code>`[^`\n]+`)"
    r"|(?P<angle><[^<>\n]+>)"
    r"|(?P<mdlink>\[[^\]\n]+\]\((?:https?|mailto):[^)\s]+\))"
    r"|(?P<bold>\*\*(?=\S)[\s\S]+?(?<=\S)\*\*|__(?=\S)[\s\S]+?(?<=\S)__)"
    r"|(?P<strike>~~(?=\S)[\s\S]+?(?<=\S)~~)"
    r"|(?P<italic>(?<![\w*])\*(?=[^\s*])[^*\n]+?(?<=\S)\*(?![\w*])|(?<![\w_])_(?=[^\s_])[^_\n]+?(?<=\S)_(?![\w_]))"
    r"|(?P<emoji>:[a-z0-9_+\-']+(?:::skin-tone-\d)?:)"
    r"|(?P<url>https?://[^\s<>()]+[^\s<>().,;:!?'\"])"
)


def _style(base: dict, **extra: bool) -> dict:
    out = dict(base)
    out.update({k: v for k, v in extra.items() if v})
    return out


def _with_style(el: Element, style: dict, allowed: tuple[str, ...]) -> Element:
    st = {k: True for k, v in style.items() if v and k in allowed}
    if st:
        el["style"] = st
    return el


_TEXT_STYLES = ("bold", "italic", "strike", "code")
_LINK_STYLES = ("bold", "italic", "strike", "code")
_MENTION_STYLES = ("bold", "italic", "strike")


def _angle(token: str, style: dict) -> Element:
    inner = token[1:-1]
    if inner.startswith("@") and re.fullmatch(r"@[UW][A-Z0-9]+", inner):
        return _with_style({"type": "user", "user_id": inner[1:]}, style, _MENTION_STYLES)
    if inner.startswith("#") and re.fullmatch(r"#C[A-Z0-9]+(\|[^>]*)?", inner):
        return _with_style({"type": "channel", "channel_id": inner[1:].split("|")[0]}, style, _MENTION_STYLES)
    if inner.startswith("!subteam^"):
        return _with_style({"type": "usergroup", "usergroup_id": inner[9:].split("|")[0]}, style, _MENTION_STYLES)
    if inner in ("!here", "!channel", "!everyone"):
        return _with_style({"type": "broadcast", "range": inner[1:]}, style, _MENTION_STYLES)
    m = re.fullmatch(r"!date\^(\d+)\^([^|^]+)(?:\^([^|]+))?(?:\|(.*))?", inner)
    if m:
        el: Element = {"type": "date", "timestamp": int(m.group(1)), "format": m.group(2)}
        if m.group(3):
            el["url"] = m.group(3)
        el["fallback"] = m.group(4) or m.group(2)
        return _with_style(el, style, _MENTION_STYLES)
    m = re.fullmatch(r"color:(#[0-9a-fA-F]{6})", inner)
    if m:
        return {"type": "color", "value": m.group(1)}
    m = re.fullmatch(r"((?:https?|mailto):[^|]+)(?:\|(.+))?", inner)
    if m:
        el = {"type": "link", "url": m.group(1)}
        if m.group(2):
            el["text"] = m.group(2)
        return _with_style(el, style, _LINK_STYLES)
    return _with_style({"type": "text", "text": token}, style, _TEXT_STYLES)


def inline(text: str, style: dict | None = None) -> list[Element]:
    """Inline markdown -> rich text elements (adjacent plain runs merged)."""
    style = style or {}
    out: list[Element] = []

    def add_text(s: str) -> None:
        if not s:
            return
        st = {k: True for k, v in style.items() if v and k in _TEXT_STYLES}
        if out and out[-1].get("type") == "text" and out[-1].get("style", {}) == st:
            out[-1]["text"] += s
            return
        el: Element = {"type": "text", "text": s}
        if st:
            el["style"] = st
        out.append(el)

    pos = 0
    for m in _INLINE.finditer(text):
        add_text(text[pos:m.start()])
        pos = m.end()
        kind, tok = m.lastgroup, m.group(0)
        if kind == "code":
            out.append(_with_style({"type": "text", "text": tok[1:-1]}, _style(style, code=True), _TEXT_STYLES))
        elif kind == "angle":
            el = _angle(tok, style)
            if el["type"] == "text":
                add_text(el["text"])
            else:
                out.append(el)
        elif kind == "mdlink":
            label, url = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", tok).groups()
            out.append(_with_style({"type": "link", "url": url, "text": label}, style, _LINK_STYLES))
        elif kind == "bold":
            out.extend(inline(tok[2:-2], _style(style, bold=True)))
        elif kind == "strike":
            out.extend(inline(tok[2:-2], _style(style, strike=True)))
        elif kind == "italic":
            out.extend(inline(tok[1:-1], _style(style, italic=True)))
        elif kind == "emoji":
            out.append({"type": "emoji", "name": tok[1:-1]})
        elif kind == "url":
            out.append(_with_style({"type": "link", "url": tok}, style, _LINK_STYLES))
    add_text(text[pos:])
    return out or [{"type": "text", "text": " "}]


def _section(text: str) -> Element:
    return {"type": "rich_text_section", "elements": inline(text)}


def markdown_to_rich_text(text: str) -> dict:
    """Markdown -> ``{"type": "rich_text", "elements": [...]}``."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    blocks: list[Element] = []
    para: list[str] = []
    i = 0

    def flush() -> None:
        if para:
            blocks.append(_section("\n".join(para)))
            para.clear()

    while i < len(lines):
        line = lines[i]
        fence = _FENCE.match(line)
        if fence:
            flush()
            body: list[str] = []
            i += 1
            while i < len(lines) and not _FENCE.match(lines[i]):
                body.append(lines[i])
                i += 1
            i += 1  # closing fence
            el: Element = {"type": "rich_text_preformatted",
                           "elements": [{"type": "text", "text": "\n".join(body) or " "}]}
            if fence.group(1):
                el["language"] = fence.group(1)
            blocks.append(el)
            continue
        if re.match(r"^\s{0,3}>\s?", line):
            flush()
            quote: list[str] = []
            while i < len(lines) and re.match(r"^\s{0,3}>\s?", lines[i]):
                quote.append(re.sub(r"^\s{0,3}>\s?", "", lines[i]))
                i += 1
            blocks.append({"type": "rich_text_quote", "elements": inline("\n".join(quote))})
            continue
        m = _LIST.match(line)
        if m:
            flush()
            while i < len(lines):
                m = _LIST.match(lines[i])
                if not m:
                    break
                indent = min(len(m.group(1).replace("\t", "  ")) // 2, 8)
                ordered = m.group(2)[0].isdigit()
                style = "ordered" if ordered else "bullet"
                prev = blocks[-1] if blocks else None
                item = _section(m.group(3))
                if prev and prev.get("type") == "rich_text_list" and prev["style"] == style \
                        and prev.get("indent", 0) == indent:
                    prev["elements"].append(item)
                else:
                    lst: Element = {"type": "rich_text_list", "style": style, "elements": [item]}
                    if indent:
                        lst["indent"] = indent
                    if ordered and int(re.match(r"\d+", m.group(2)).group(0)) > 1:
                        lst["offset"] = int(re.match(r"\d+", m.group(2)).group(0)) - 1
                    blocks.append(lst)
                i += 1
            continue
        if not line.strip():
            flush()
            i += 1
            continue
        para.append(line)
        i += 1
    flush()
    return {"type": "rich_text", "elements": blocks or [_section(" ")]}


def sanitize(elements: Any) -> list[Element]:
    """Keep only documented rich text block elements (agent-supplied raw ``elements``)."""
    out: list[Element] = []
    for el in elements if isinstance(elements, list) else []:
        if not isinstance(el, dict) or el.get("type") not in ALLOWED_BLOCK:
            continue
        kids = el.get("elements")
        if el["type"] == "rich_text_list":
            kids = [k for k in kids or [] if isinstance(k, dict) and k.get("type") == "rich_text_section"]
            kids = [dict(k, elements=[e for e in k.get("elements") or [] if isinstance(e, dict)
                                      and e.get("type") in ALLOWED_INLINE]) for k in kids]
        else:
            kids = [e for e in kids or [] if isinstance(e, dict) and e.get("type") in ALLOWED_INLINE]
        if kids:
            out.append(dict(el, elements=kids))
    return out


def plain_text(rich: dict) -> str:
    """Rough plain text of a rich_text object (fallback / notification text)."""
    parts: list[str] = []

    def walk(el: Any) -> None:
        if isinstance(el, dict):
            t = el.get("type")
            if t == "text" or (t == "link" and el.get("text")):
                parts.append(str(el.get("text")))
            elif t == "link":
                parts.append(str(el.get("url")))
            elif t == "emoji":
                parts.append(f":{el.get('name')}:")
            elif t == "date":
                parts.append(str(el.get("fallback") or ""))
            for k in el.get("elements") or []:
                walk(k)
            if t in ("rich_text_section", "rich_text_quote", "rich_text_preformatted"):
                parts.append(" ")

    walk(rich)
    return " ".join("".join(parts).split())
