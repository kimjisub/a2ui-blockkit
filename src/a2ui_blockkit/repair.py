"""Targeted repair of a Block Kit payload Slack refused with ``invalid_blocks``. Pure.

Slack names the offending element in ``response_metadata.messages`` with a JSON pointer::

    [ERROR] downloading image failed [json-pointer:/blocks/1/rows/1/items/0/block/image_url]
    [ERROR] invalid trigger url [json-pointer:/blocks/1/elements/3]
    [ERROR] unsupported element: rich_text_element [json-pointer:/blocks/6/element]

Some of these are only knowable at post time (Slack downloads every image URL and checks workflow
triggers server-side), so a renderer cannot rule them out. :func:`repair_blocks` replaces exactly
the named element with something Slack will take, keeping the rest of the card:

* image (block, layout child, context element) -> its alt text as context; image accessory, card
  hero image / icon -> removed
* video block (thumbnail download failed) -> a context link to the video
* workflow_button -> a link button to the same URL
* rich_text_input -> multiline plain_text_input

The URLs that failed come back too, so later renders of the same surface can strip them up front
(:func:`strip_urls`). Anything else is left to the caller's conservative re-render.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from .blockkit import MAX_ALT_TEXT, Block, clip, esc

_POINTER = re.compile(r"\[json-pointer:(/[^\]]*)\]")
_TEXT_TYPES = frozenset({"plain_text", "mrkdwn"})
_LIST_PARENTS = frozenset({"elements", "items", "rows", "child_blocks"})   # empty -> drop the owner


@dataclass
class Repair:
    blocks: list[Block]
    notes: list[str] = field(default_factory=list)       # one per element replaced
    urls: set[str] = field(default_factory=set)           # image / trigger URLs Slack refused
    complete: bool = True                                 # every reported pointer was handled


def slack_error_messages(exc_or_response: Any) -> list[str]:
    """``response_metadata.messages`` of a Slack Web API error (``SlackApiError`` or a response dict)."""
    resp = getattr(exc_or_response, "response", exc_or_response)
    try:
        data = resp.data if hasattr(resp, "data") else dict(resp or {})
        msgs = (data.get("response_metadata") or {}).get("messages") or []
    except Exception:
        return []
    return [str(m) for m in msgs if isinstance(m, (str, bytes))] if isinstance(msgs, list) else []


def parse_pointer(pointer: str) -> list[str]:
    """RFC 6901 pointer -> reference tokens (``~1`` -> ``/``, ``~0`` -> ``~``)."""
    return [t.replace("~1", "/").replace("~0", "~") for t in pointer.split("/")[1:]] if pointer.startswith("/") else []


def pointer_errors(messages: Any) -> list[tuple[str, list[str]]]:
    """``(message, tokens)`` for every message that carries a json-pointer into ``blocks``.
    *messages* may be the list itself, a Slack response or an SDK exception."""
    if not isinstance(messages, list):
        messages = slack_error_messages(messages)
    out = []
    for m in messages:
        for p in _POINTER.findall(str(m)):
            tokens = parse_pointer(p)
            if tokens and tokens[0] == "blocks":
                out.append((_POINTER.sub("", str(m)).strip(), tokens))
    return out


def _walk(root: Any, tokens: list[str]) -> Optional[list[tuple[Any, Any, Any]]]:
    """The chain ``[(container, key, node), ...]`` along *tokens*, or ``None`` if it does not resolve."""
    chain, node = [], root
    for tok in tokens:
        if isinstance(node, list):
            if not tok.isdigit() or int(tok) >= len(node):
                return None
            key: Any = int(tok)
        elif isinstance(node, dict):
            if tok not in node:
                return None
            key = tok
        else:
            return None
        chain.append((node, key, node[key]))
        node = node[key]
    return chain


def _alt(node: dict) -> str:
    return clip(str(node.get("alt_text") or "image"), MAX_ALT_TEXT)


def _context(text: str) -> Block:
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": text}]}


def _plain(rich: Any) -> str:
    """Flatten a rich_text initial_value to its text."""
    if isinstance(rich, dict):
        if rich.get("type") == "text":
            return str(rich.get("text") or "")
        return "".join(_plain(e) for e in rich.get("elements") or [])
    return ""


_DROP = object()


def _replacement(node: dict, container: Any, key: Any, owner: Optional[dict]) -> tuple[Any, str, str]:
    """``(replacement | _DROP | None, note, failed_url)`` for *node* at ``container[key]``;
    ``None`` = not a kind this module repairs. *owner* is the typed dict holding *container*."""
    t = node.get("type")
    if t == "image":
        url = str(node.get("image_url") or "")
        note = f"image {url or '(slack file)'} could not be loaded by Slack; showing its alt text"
        if isinstance(container, dict) and key != "block":
            return _DROP, note, url        # accessory, card hero_image / icon: just remove it
        if owner is not None and owner.get("type") == "context":
            return {"type": "mrkdwn", "text": f"🖼 {esc(_alt(node))}"}, note, url
        return _context(f"🖼 {esc(_alt(node))}"), note, url
    if t == "video":
        title = (node.get("title") or {}).get("text") or "video"
        link = str(node.get("title_url") or node.get("video_url") or "")
        return (_context(f"▶️ <{link}|{esc(title)}>" if link else f"▶️ {esc(title)}"),
                "video could not be embedded by Slack; showing a link", str(node.get("thumbnail_url") or ""))
    if t == "workflow_button":
        url = str(((node.get("workflow") or {}).get("trigger") or {}).get("url") or "")
        btn: Block = {"type": "button", "text": node.get("text") or {"type": "plain_text", "text": "Run workflow"},
                      "action_id": node.get("action_id") or "a2ui:wf:repaired"}
        if url:
            btn["url"] = url
        if node.get("style"):
            btn["style"] = node["style"]
        return btn, "Slack refused the workflow trigger URL; showing a link button", url
    if t == "rich_text_input":
        el: Block = {"type": "plain_text_input", "multiline": True}
        for k in ("action_id", "placeholder", "focus_on_load", "dispatch_action_config"):
            if k in node:
                el[k] = node[k]
        if node.get("initial_value"):
            el["initial_value"] = clip(_plain(node["initial_value"]), 3000)
        return el, "Slack refused the rich-text input here; showing a multiline text input", ""
    return None, "", ""


def _apply(container: Any, key: Any, value: Any) -> None:
    if value is _DROP and isinstance(container, dict) and key != "block":
        container.pop(key, None)
    else:
        container[key] = value


def _cleanup(node: Any) -> Any:
    """Remove ``_DROP`` markers; a layout item / list owner left empty is dropped too."""
    if isinstance(node, list):
        return [x for x in (_cleanup(v) for v in node) if x is not _DROP]
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if v is _DROP:
                if k == "block":
                    return _DROP
                continue
            v = _cleanup(v)
            if v is _DROP:
                if k == "block":
                    return _DROP
                continue
            if isinstance(v, list) and not v and k in _LIST_PARENTS:
                return _DROP
            out[k] = v
        return out
    return node


def repair_blocks(blocks: list[Block], errors: list[tuple[str, list[str]]]) -> Optional[Repair]:
    """Apply a repair for each ``(message, tokens)`` from :func:`pointer_errors`. ``None`` when
    nothing could be repaired; ``complete=False`` when some pointers were left as they are."""
    if not errors:
        return None
    root = {"blocks": copy.deepcopy(blocks)}
    rep = Repair(blocks=[])
    fixes = []
    for message, tokens in errors:
        chain = _walk(root, tokens)
        if not chain:
            rep.complete = False
            continue
        # the innermost typed element / block on the path (a field like image_url or a text
        # object belongs to the element that holds it)
        idx = next((i for i in range(len(chain) - 1, -1, -1) if isinstance(chain[i][2], dict)
                    and chain[i][2].get("type") and chain[i][2].get("type") not in _TEXT_TYPES), None)
        if idx is None:
            rep.complete = False
            continue
        container, key, node = chain[idx]
        owner = next((c[2] for c in reversed(chain[:idx]) if isinstance(c[2], dict) and c[2].get("type")), None)
        value, note, url = _replacement(node, container, key, owner)
        if value is None:
            rep.complete = False
            continue
        fixes.append((container, key, value))
        rep.notes.append(f"{note} ({message or 'invalid_blocks'})")
        if url:
            rep.urls.add(url)
    if not fixes:
        return None
    for container, key, value in fixes:
        _apply(container, key, value)
    rep.blocks = [b for b in _cleanup(root["blocks"]) if b is not _DROP]
    return rep


def _url_of(node: dict) -> str:
    t = node.get("type")
    if t == "image":
        return str(node.get("image_url") or "")
    if t == "video":
        return str(node.get("thumbnail_url") or "")
    if t == "workflow_button":
        return str(((node.get("workflow") or {}).get("trigger") or {}).get("url") or "")
    return ""


def strip_urls(blocks: list[Block], urls: Any) -> tuple[list[Block], list[str]]:
    """Replace every image / video / workflow button using one of *urls* (URLs Slack refused
    before), the same way :func:`repair_blocks` does. Returns ``(blocks, notes)``."""
    urls = set(urls or ())
    if not urls:
        return blocks, []
    root = {"blocks": copy.deepcopy(blocks)}
    fixes, notes = [], []

    def visit(node: Any, container: Any, key: Any, owner: Optional[dict]) -> None:
        if isinstance(node, dict):
            if node.get("type") and _url_of(node) in urls and _url_of(node):
                value, note, _ = _replacement(node, container, key, owner)
                if value is not None:
                    fixes.append((container, key, value))
                    notes.append(note)
                    return
            nxt = node if node.get("type") else owner
            for k, v in node.items():
                visit(v, node, k, nxt)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                visit(v, node, i, owner)

    visit(root["blocks"], root, "blocks", None)
    if not fixes:
        return blocks, []
    for container, key, value in fixes:
        _apply(container, key, value)
    return [b for b in _cleanup(root["blocks"]) if b is not _DROP], notes
