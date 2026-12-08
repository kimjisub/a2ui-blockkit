"""Tool definitions for agent hosts: the ``a2ui_render`` / ``a2ui_capabilities`` schemas, the
JSON reply of a render, the capabilities payload and the agent guidance text.

Any agent framework can expose these two tools; :mod:`a2ui_blockkit.manager` implements them and
``examples/mcp_server.py`` serves them over MCP.
"""
from __future__ import annotations

from importlib import resources
from typing import Any, Optional

from . import catalog as _catalog

RENDER_TOOL = "a2ui_render"
CAPABILITIES_TOOL = "a2ui_capabilities"

TOOL_DESCRIPTION = """Post interactive Slack cards: buttons, forms, tables, charts. Shows an A2UI v1.0 card in the CURRENT Slack conversation, updates it, and exchanges function calls with it. Use a card for choices/approvals, forms with several fields, comparisons (tables, charts), progress/plans and alerts; answer facts, explanations and chat in plain text.
`messages`: A2UI envelopes, each {"version":"1.0", <one of>}:
- createSurface {surfaceId, catalogId, components[], dataModel{}, sendDataModel?}: posts a card. An existing surfaceId is an INTEGRITY_ERROR; deleteSurface + createSurface in one call rebuilds it in place.
- updateComponents {surfaceId, components[]} (merge by id) / updateDataModel {surfaceId, path (default "/"), value (null deletes)}: edit the same message.
- deleteSurface {surfaceId}: strikes the card through.
- callRendererFunction {functionCallId, callFunction{@call, catalogId, args}}: Slack catalog notify / copyText / getDataModel; the answer is a rendererFunctionResponse in the result.
- agentFunctionResponse {functionCallId, value | error{code,message}}: answer a callAgentFunction.
Components: FLAT list, each {id, component}; one id is "root"; children are ids. Values: literals, {"@path":"/x"} (relative in list templates), {"@call":fn,"args":{}}: formatString ("Hi ${/name}"), formatNumber, formatCurrency, formatDate (TR35), pluralize, and/or/not.
Basic catalog: Text (markdown; "# x" header; caption), Column, Row, List (template {componentId,path}), Card, Divider, Image, Icon, Video, AudioPlayer, Button {child, variant primary|default|borderless, action {event{name,context}} | {functionCall}}, TextField (shortText|longText|number|obscured), CheckBox, ChoicePicker, Slider, DateTimeInput, Tabs (real tab bar, local switching), Modal {trigger, content} (a Slack modal; its primary button is Submit; a Modal inside a modal pushes a view).
Slack catalog (catalogId https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json; includes every basic component; details via a2ui_capabilities): Card {title, subtitle, body, heroImage, actions[≤3 Button ids]}, Carousel {children: Cards ≤10}, Section {text, fields[], accessory}, Header, Markdown, RichText {text: markdown + <@U…> mentions}, Context, Alert {text, level}, Container {title, children}, Layout {rows:[{items:[{child, width, align}]}]} (a Row with weights/justify is a real side-by-side layout), Table / DataTable {caption, columns[{label,key,type}], rows, pageSize, action (row button)}, DataVisualization {title, chartType pie|bar|area|line, segments | categories+series}, Plan {title, tasks} / TaskCard (live progress; update with updateDataModel), ContextActions {children: FeedbackButtons {action} / IconButton}, Select {kind static|external|users|conversations|channels, multi, value}, Overflow {children: Buttons}, WorkflowButton, FileInput (modals), AuthProvider (modals/App Home), Video {embed}, File.
@checks on inputs/buttons (required, regex, length, numeric, email...) block the press with inline errors. @accessibility maps to Slack labels and alt text. Optional @metadata.extensions.slack: color (Card colour bar), style danger + confirm {title,text,confirm,deny} (Button), inputType email|url|rich_text (TextField), stream false (Plan), native false (classic blocks only).
A function no catalog implements (e.g. {"@call":"verifyProvider"}) is yours: bindings and checks using it, or a Button functionCall, produce callAgentFunction (in this result, or delivered later as "[A2UI callAgentFunction] {...}"); answer with agentFunctionResponse.
A press arrives as "[A2UI action] surface=<id> action=<name> context=<json>" (plus dataModel if sendDataModel); bind inputs into event.context to receive them. The card then freezes until you update or delete it. Inputs that other components read re-render locally on change.
Errors come back as A2UI error messages (VALIDATION_FAILED with a JSON pointer, INTEGRITY_ERROR, CATALOG_NOT_FOUND, EXPRESSION_ERROR); invalid envelopes are skipped, the rest apply.
Slack limits: 50 blocks per message (100 in modals/App Home), 75-char button labels, one table per message. Only the current Slack conversation."""

RENDER_SCHEMA: dict = {
    "name": RENDER_TOOL,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "type": "object",
        "properties": {
            "messages": {
                "type": "array",
                "description": "A2UI v1.0 agent->renderer envelopes, applied in order.",
                "items": {"type": "object"},
            },
            "progressive": {
                "type": "boolean",
                "description": "Render after each envelope (throttled to one card edit per second) so the card "
                               "builds up visibly, like a streamed A2UI surface. Default false: all envelopes "
                               "are coalesced into one post/edit.",
            },
        },
        "required": ["messages"],
    },
}

CAPABILITIES_SCHEMA: dict = {
    "name": CAPABILITIES_TOOL,
    "description": ("Return this Slack renderer's A2UI v1.0 capabilities: supported catalog ids, the Slack catalog "
                    "definition (Slack-native components and functions), Slack limits and the authoring guide "
                    "(when to use a card, recipes). Call once before building complex cards."),
    "parameters": {"type": "object", "properties": {}},
}

CAPABILITY_NOTES = {
    "components": "basic catalog: all 18 components; Slack catalog: every basic component plus the Slack-native "
                  "blocks and elements (see inlineCatalogs)",
    "functions": "basic catalog: all 14 (rendererOnly); Slack catalog: notify, copyText (rendererOrAgent), "
                 "getDataModel (agentOnly); any other function is an agent function (callAgentFunction)",
    "extensions": "@metadata.extensions.slack: color (Card colour bar), style danger and confirm (Button), "
                  "inputType email|url|rich_text (TextField), slackFile {id|url} (Image), push false (nested Modal "
                  "inline), stream false (Plan / TaskCard), native true|false (new Slack blocks on/off), layout true "
                  "(side-by-side Row in the basic catalog)",
    "surfaces": "messages (chat.postMessage / chat.update, chat.*Stream for Plan roots), modals (views.open / "
                "update / push), App Home (views.publish) when the host creates a home session",
    "limits": "50 blocks per message (100 in modals and App Home; layout / container children count), 75-char button "
              "labels, 3000-char text sections, 12,000 markdown chars, 100 select options, one table per message (100 "
              "rows x 20 columns), data table 200 rows / 20,000 chars, 2 charts per message, 10 carousel cards, 3 card "
              "actions, 5 layout rows x 3 items, 10 container children, 50 plan tasks",
    "inputs": "input values reach the agent with a button press (in the action context or sendDataModel); "
              "inputs that other components read re-render the card locally on change",
}


GUIDANCE_COMPACT_MAX_CHARS = 3500   # fits host system-prompt section budgets (e.g. 4,000 chars)


def agent_guidance(compact: bool = False) -> str:
    """The authoring guide for models. ``compact=False``: ``prompts/agent_guidance.md`` (when to
    emit a card, cheat-sheet, recipes; returned by ``a2ui_capabilities``). ``compact=True``:
    ``prompts/agent_guidance_compact.md`` (≤ :data:`GUIDANCE_COMPACT_MAX_CHARS`), meant for a
    system prompt so the model knows the tool exists and when to use it on every turn."""
    name = "prompts/agent_guidance_compact.md" if compact else "prompts/agent_guidance.md"
    try:
        return resources.files(__package__).joinpath(name).read_text(encoding="utf-8")
    except (FileNotFoundError, OSError):  # pragma: no cover - packaging error
        return ""


def capabilities(include_guidance: bool = True) -> dict:
    """The ``a2ui_capabilities`` tool reply."""
    out: dict[str, Any] = {"a2uiRendererCapabilities": _catalog.renderer_capabilities(),
                           "surface": "slack-block-kit", "notes": CAPABILITY_NOTES}
    if include_guidance:
        out["agentGuidance"] = agent_guidance()
    return out


def tool_result(plan: Any, results: list[dict], responses: Optional[list[dict]] = None) -> dict:
    """The render tool's JSON reply: applied surfaces, renderer -> agent ``error`` messages, and the
    other renderer -> agent messages (``rendererFunctionResponse``, ``callAgentFunction``)."""
    errors = list(plan.errors)
    to_agent: list[dict] = []
    for msg in list(plan.responses) + list(responses or []):
        (errors if "error" in msg else to_agent).append(msg)
    for item in results:
        errors += item.pop("errors", [])
        to_agent += item.pop("agentCalls", [])
    out: dict[str, Any] = {"ok": not errors, "surfaces": results}
    if to_agent:
        out["rendererToAgent"] = to_agent
        if any("callAgentFunction" in m for m in to_agent):
            out["hint_rpc"] = ("The card needs agent functions: answer each callAgentFunction with an "
                               "agentFunctionResponse envelope in a2ui_render (value or error).")
    if errors:
        out["errors"] = errors
        out["hint"] = "Envelopes with errors were skipped or rendered best-effort; fix them and send again."
    if plan.notes:
        out["notes"] = plan.notes
    return out


def slack_error(exc: BaseException) -> str:
    """A readable Slack Web API error (``error`` code plus ``response_metadata.messages``)."""
    resp = getattr(exc, "response", None)
    try:
        data = resp.data if hasattr(resp, "data") else dict(resp or {})
        detail = data.get("error") or str(exc)
        extra = (data.get("response_metadata") or {}).get("messages")
        return f"{detail}: {'; '.join(extra)}" if extra else str(detail)
    except Exception:
        return str(exc)
