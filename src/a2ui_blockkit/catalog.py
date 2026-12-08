"""A2UI catalogs known to this renderer: loading, lookup and the capabilities advertisement.

Pure module (reads the JSON catalog files shipped with the package at import time, nothing else).

A catalog definition uses the A2UI v1.0 ``catalog_definition.json`` shape (components and
functions described as JSON Schema). This module only extracts what the renderer needs to make
decisions: per component the required and enumerated properties and whether it is ``Checkable``;
per function its ``returnType``, ``allowedCallers``, ``requiresUserActivation`` and argument names.

Two catalogs are registered:

* the A2UI v1.0 **basic catalog** (``catalogs/basic_catalog_v1_0.json``, vendored unmodified);
* this package's **Slack catalog** (``catalogs/slack_catalog_v1_0.json``). It may re-export basic
  components (an entry that is only ``{"$ref": "<basic catalog id>#/components/<Name>"}``) and adds
  the Slack-native components and functions, so a surface created with the Slack catalog id can
  use both without per-component ``@catalogId``.

Catalog ids that resolve to the Slack catalog (aliases): the id this project used while it was a
Hermes plugin, and the id of the A2UI Composer "Slack Block Kit Preview" sample.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

PROTOCOL_VERSION = "1.0"
BASIC_CATALOG_ID = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
SLACK_CATALOG_ID = "https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json"
# Older / third-party ids accepted for the Slack catalog.
LEGACY_SLACK_CATALOG_ID = "https://github.com/kimjisub/hermes-a2ui-slack/catalogs/slack/v1/catalog.json"
COMPOSER_SLACK_CATALOG_ID = "https://a2ui-project.github.io/composer/catalogs/slack/v1"
SLACK_CATALOG_ALIASES = (LEGACY_SLACK_CATALOG_ID, COMPOSER_SLACK_CATALOG_ID)

_HERE = Path(__file__).resolve().parent / "catalogs"


@dataclass
class ComponentDef:
    name: str
    required: tuple[str, ...] = ()
    enums: dict[str, tuple[str, ...]] = field(default_factory=dict)
    properties: tuple[str, ...] = ()
    checkable: bool = False
    # the catalog whose renderer mapping draws this component (a re-exported basic component
    # keeps the basic mapping)
    origin: str = ""


@dataclass
class FunctionDef:
    name: str
    return_type: str = "any"
    allowed_callers: str = "rendererOnly"
    requires_user_activation: bool = False
    args: tuple[str, ...] = ()
    required_args: tuple[str, ...] = ()
    min_items: dict[str, int] = field(default_factory=dict)


@dataclass
class Catalog:
    catalog_id: str
    components: dict[str, ComponentDef]
    functions: dict[str, FunctionDef]
    raw: dict


def _schema_parts(schema: dict) -> list[dict]:
    parts = [schema]
    for sub in schema.get("allOf") or []:
        if isinstance(sub, dict):
            parts.append(sub)
    return parts


def _component_def(name: str, schema: dict, origin: str) -> ComponentDef:
    required: list[str] = []
    props: dict[str, Any] = {}
    checkable = False
    for part in _schema_parts(schema):
        if str(part.get("$ref") or "").endswith("/Checkable"):
            checkable = True
        required += [r for r in part.get("required") or [] if isinstance(r, str)]
        props.update(part.get("properties") or {})
    enums = {k: tuple(v["enum"]) for k, v in props.items() if isinstance(v, dict) and isinstance(v.get("enum"), list)}
    return ComponentDef(name=name, required=tuple(dict.fromkeys(r for r in required if r != "component")),
                        enums=enums, properties=tuple(k for k in props if k != "component"), checkable=checkable,
                        origin=origin)


def _function_def(name: str, schema: dict) -> FunctionDef:
    args_schema = ((schema.get("properties") or {}).get("args") or {})
    arg_props = args_schema.get("properties") or {}
    min_items = {k: int(v["minItems"]) for k, v in arg_props.items() if isinstance(v, dict) and "minItems" in v}
    return FunctionDef(
        name=name, return_type=str(schema.get("returnType") or "any"),
        allowed_callers=str(schema.get("allowedCallers") or "rendererOnly"),
        requires_user_activation=bool(schema.get("requiresUserActivation")),
        args=tuple(arg_props), required_args=tuple(args_schema.get("required") or ()), min_items=min_items)


def _resolve_includes(raw: dict, known: dict[str, "Catalog"]) -> tuple[dict, dict[str, str]]:
    """Replace ``{"$ref": "<catalog id>#/components/<Name>"}`` entries with the referenced
    component schema of an already loaded catalog. Returns the resolved definition and
    ``{component: origin catalog id}``."""
    out = copy.deepcopy(raw)
    origins: dict[str, str] = {}
    for name, schema in list((out.get("components") or {}).items()):
        ref = schema.get("$ref") if isinstance(schema, dict) and len(schema) == 1 else None
        if not isinstance(ref, str) or "#/components/" not in ref:
            continue
        cat_id, _, comp = ref.partition("#/components/")
        src = known.get(cat_id)
        target = ((src.raw.get("components") or {}).get(comp) if src else None)
        if src is not None and isinstance(target, dict):
            out["components"][name] = copy.deepcopy(target)
            origins[name] = src.catalog_id
    return out, origins


def parse_catalog(raw: dict, known: Optional[dict[str, "Catalog"]] = None) -> Catalog:
    """Build a :class:`Catalog` from an A2UI catalog definition (``catalog_definition.json``).

    ``known``: catalogs a ``{"$ref": "<id>#/components/<Name>"}`` entry may re-export from."""
    if not isinstance(raw, dict) or not isinstance(raw.get("catalogId"), str):
        raise ValueError("a catalog definition needs a string catalogId")
    resolved, origins = _resolve_includes(raw, known or {})
    cid = str(raw["catalogId"])
    comps = {k: _component_def(k, v, origins.get(k) or cid) for k, v in (resolved.get("components") or {}).items()
             if isinstance(v, dict)}
    funcs = {k: _function_def(k, v) for k, v in (resolved.get("functions") or {}).items() if isinstance(v, dict)}
    return Catalog(cid, comps, funcs, resolved)


def _read(name: str) -> dict:
    return json.loads((_HERE / name).read_text(encoding="utf-8"))


BASIC = parse_catalog(_read("basic_catalog_v1_0.json"))
# Shipped definition (``$ref`` includes not resolved): what agents read.
SLACK_DEFINITION: dict = _read("slack_catalog_v1_0.json")
SLACK = parse_catalog(SLACK_DEFINITION, {BASIC.catalog_id: BASIC})

DEFAULT_CATALOGS: dict[str, Catalog] = {BASIC.catalog_id: BASIC, SLACK.catalog_id: SLACK,
                                        **{alias: SLACK for alias in SLACK_CATALOG_ALIASES}}


def canonical(catalog_id: Optional[str]) -> str:
    """The canonical id of *catalog_id* (aliases of the Slack catalog map to its id)."""
    cat = DEFAULT_CATALOGS.get(catalog_id or "")
    return cat.catalog_id if cat is not None else str(catalog_id or "")


# Functions this renderer executes itself. Anything else that resolves to a known catalog is an
# agent-side function (A2UI v1.0 "fallback to agent RPC").
LOCAL_FUNCTIONS: dict[str, frozenset[str]] = {
    BASIC_CATALOG_ID: frozenset(BASIC.functions),
    SLACK_CATALOG_ID: frozenset(SLACK.functions),
    **{alias: frozenset(SLACK.functions) for alias in SLACK_CATALOG_ALIASES},
}


def component_def(name: str, catalog_id: Optional[str], catalogs: Optional[dict[str, Catalog]] = None) -> Optional[ComponentDef]:
    cat = (catalogs or DEFAULT_CATALOGS).get(catalog_id or "")
    return cat.components.get(name) if cat else None


def renderer_capabilities() -> dict:
    """The ``a2uiRendererCapabilities`` object (``renderer_capabilities.json``) for this renderer.

    ``inlineCatalogs`` carries the Slack catalog definition so an agent that does not already know
    it can read the extra components and functions."""
    return {"1.0": {"supportedCatalogIds": [BASIC_CATALOG_ID, SLACK_CATALOG_ID, *SLACK_CATALOG_ALIASES],
                    "inlineCatalogs": [SLACK_DEFINITION]}}
