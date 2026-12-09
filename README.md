# a2ui-blockkit

Render [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) (Agent-to-UI) surfaces as native
Slack Block Kit and route every interaction back to the agent. A framework-agnostic Python
library: bring a Slack client, a surface store and an agent sink.

[한국어 README](README.ko.md) · Extracted from
[hermes-a2ui-slack](https://github.com/kimjisub/hermes-a2ui-slack), now a thin Hermes Agent
adapter over this package.

- **Every Block Kit block and element** is reachable from A2UI: cards, carousels, layouts with real
  side-by-side columns, containers, data tables, charts, plans and task cards (streamed), rich
  text, alerts, context actions with feedback buttons, every select menu, file input, workflow
  buttons, auth providers.
- **Two-way**: button presses, row actions, feedback, select and form values come back as A2UI
  `action` events; agent-side functions as `callAgentFunction`.
- **Honest fallbacks**: blocks Slack supports on one surface only (alert → modals, data table →
  messages, …) degrade to classic blocks elsewhere; a payload Slack rejects is re-rendered with
  classic blocks only.
- Standard library only (Slack SDK and Bolt glue are optional extras). Python 3.11+.

Slack has no official A2UI support; its agent direction is new Block Kit blocks (plan, task card,
card, carousel, data table, data visualization, context actions). This library maps A2UI onto
them and cites the Block Kit reference page for each mapping.

```python
from a2ui_blockkit import SurfaceManager, Session, MemoryStore
from a2ui_blockkit.slack import SlackSdkClient

manager = SurfaceManager(SlackSdkClient(app.client), store=MemoryStore(), sink=my_sink)
await manager.render(Session.slack(channel, thread_ts, user_id), messages)
# slack_bolt: a2ui_blockkit.bolt.attach(app, manager)
```

## Install

Not on PyPI; install from GitHub:

```bash
pip install "a2ui-blockkit @ git+https://github.com/kimjisub/a2ui-blockkit"         # core
pip install "a2ui-blockkit[bolt] @ git+https://github.com/kimjisub/a2ui-blockkit"   # + slack_bolt glue
pip install "a2ui-blockkit[mcp] @ git+https://github.com/kimjisub/a2ui-blockkit"    # + MCP server example
```

## How it fits together

| Piece | What it does |
|---|---|
| `SurfaceManager.render(session, messages)` | Applies A2UI envelopes (`createSurface`, `updateComponents`, `updateDataModel`, `deleteSurface`, `callRendererFunction`, `agentFunctionResponse`) and posts / edits Slack messages, views or streams. Returns the tool reply. |
| `SurfaceManager.handle_interaction(payload, ack)` | One entry for `block_actions`, `view_submission` and `block_suggestion`. Acks fast, then hands events to the sink. |
| `SlackClient` | Slack Web API calls (`SlackSdkClient` wraps `slack_sdk`), with optional streaming methods. |
| `SurfaceStore` | Surface records (`MemoryStore`, `JsonFileStore`). |
| `AgentSink` | Where events go: `deliver(event)` or a `(session_key, text) -> bool` callable. |
| `Authorizer` | Who may press (`requester_only` default, `anyone`, `AllowList`). |
| `tools.RENDER_SCHEMA`, `tools.CAPABILITIES_SCHEMA` | Tool definitions for any agent framework (`a2ui_render`, `a2ui_capabilities`). |
| `agent_guidance()` | The authoring guide for models (see [Getting agents to actually use it](#getting-agents-to-actually-use-it)). |
| `lint_blocks(blocks, surface)` | Checks emitted Block Kit against the documented limits. |

`examples/bolt_app.py` is a Socket Mode app; `examples/mcp_server.py` serves the tools over MCP
for Claude Code and other MCP agents.

### Surfaces

| Surface | Session | Slack API |
|---|---|---|
| Message (thread or channel) | `Session.slack(channel, thread_ts, user_id)` | `chat.postMessage`, `chat.update`; `chat.startStream` / `appendStream` / `stopStream` for Plan / TaskCard roots |
| Modal | an A2UI `Modal` inside any surface | `views.open`, `views.update`, `views.push` (a Modal inside a modal) |
| App Home | `Session.home(user_id)` | `views.publish` |

## Catalogs

| Catalog id | Content |
|---|---|
| `https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json` | A2UI basic catalog: Text, Image, Icon, Video, AudioPlayer, Row, Column, List, Card, Tabs, Modal, Divider, Button, TextField, CheckBox, ChoicePicker, Slider, DateTimeInput. |
| `https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json` | **Slack catalog**: every basic component (re-exported) plus the Slack-native components below. Use this id to get native blocks. |
| `https://a2ui-project.github.io/composer/catalogs/slack/v1` | Alias of the Slack catalog. Accepts the A2UI Composer Slack sample shapes: Table `columns[].header` with rows of cell arrays, `MarketSnapshot`, the v0.9 `{"path"}` / `{"call", "args"}` spellings and `version: "v0.9"` envelopes. |

With the basic catalog id the output stays classic Block Kit (sections, actions, inputs, …).
Under the Slack catalog id the same components use native blocks where they fit: a basic `Card`
becomes a `card` block, a `Row` a `layout` block. `@metadata.extensions.slack.native: true|false`
overrides this per component.

### Slack catalog components

| Component | Props (abridged) |
|---|---|
| `Card` | `title`, `subtitle`, `body`, `subtext`, `heroImage`, `iconUrl` or `slackIcon`, `actions` (≤3 Button ids); or a basic `child` |
| `Carousel` | `children` (≤10 Cards) |
| `Section` | `text`, `fields[]` (≤10), `accessory` (component id), `expand` |
| `Header`, `Markdown`, `Alert` | `text` (+ Alert `level`: default, info, warning, error, success) |
| `RichText` | `text` (markdown + Slack mention syntax) or raw `elements` |
| `Context` | `children` (Text, Icon, Image; ≤10) |
| `Container` | `title`, `subtitle`, `children` (≤10), `width`, `collapsible`, `collapsed`, `headerDivider`, `iconUrl` |
| `Layout` | `label`, `labelVisible`, `gridLines`, `rows: [{items: [{child, width, align}]}]` |
| `Table` | `columns[{label or header, key, align, wrap, type}]`, `rows` |
| `DataTable` | `caption`, `columns`, `rows`, `pageSize`, `rowHeaderColumn`, `action` + `actionLabel` (row button) |
| `DataVisualization` | `title`, `chartType` (pie, bar, area, line), `segments` or `categories` + `series`, `xLabel`, `yLabel` |
| `Plan`, `TaskCard` | `title`, `tasks` or TaskCard children; a task has `taskId`, `title`, `status`, `details`, `output`, `sources` |
| `ContextActions` | `children`: `FeedbackButtons {positiveLabel, negativeLabel, action}`, `IconButton {label, action, confirm}` |
| `Select` | `kind` (static, external, users, conversations, channels), `multi`, `value`, `options`, `optionGroups`, `filter`, `maxSelected`, `minQueryLength`, `confirm` |
| `Overflow` | `children` (2–5 Buttons) |
| `WorkflowButton` | `label`, `url` (link trigger), `inputs[{name, value}]`, `variant` |
| `FileInput` | `label`, `value`, `filetypes`, `maxFiles` (modals) |
| `AuthProvider` | `value`, `name`, `connected`, `description`, `iconUrl`, `authUrl`, `disconnectUrl`, `identity`, `context`, `action` |
| `Video` | `url`, `posterUrl`, `title`, `titleUrl`, `description`, `providerName`, `authorName`, `embed` |
| `File` | `url`, `name` |

Basic components also read `@metadata.extensions.slack`: `color` (Card colour bar), `style:
"danger"` and `confirm {title, text, confirm, deny, style}` (Button), `inputType` email / url /
rich_text (TextField; rich-text input in modals and App Home, a multiline plain-text input in
messages, where Slack refuses `rich_text_input`), `slackFile {id|url}` (Image), `push: false` (nested Modal shown inline),
`stream: false` (Plan / TaskCard), `layout: true` (side-by-side Row in the basic catalog).

## Block Kit coverage

**full**: produced with its documented fields and limits. **partial**: produced with a documented
restriction. **none**: cannot be produced; the fallback is named.

### Blocks

| Block Kit block | A2UI component / prop | Status | Doc |
|---|---|---|---|
| Actions | `Button`s (consecutive or in a Row), `Overflow`, `WorkflowButton`, `CheckBox`, tab bar | full | [actions-block](https://docs.slack.dev/reference/block-kit/blocks/actions-block) |
| Alert | `Alert {text, level}` | partial: native in modals only (Slack restriction); a section with a level emoji in messages and App Home | [alert-block](https://docs.slack.dev/reference/block-kit/blocks/alert-block) |
| Auth provider | `AuthProvider` | partial: modals and App Home only (Slack restriction); `authUrl` / `disconnectUrl` need the app manifest's `features.user_connections`; section + button in messages | [auth-provider-block](https://docs.slack.dev/reference/block-kit/blocks/auth-provider-block) |
| Card | `Card` (Slack), or a basic `Card` whose content fits | full in messages; classic blocks in modals and App Home | [card-block](https://docs.slack.dev/reference/block-kit/blocks/card-block) |
| Carousel | `Carousel {children: Cards}` | full in messages (≤10 cards) | [carousel-block](https://docs.slack.dev/reference/block-kit/blocks/carousel-block) |
| Container | `Container`; a Column with a heading inside a layout item | full | [container-block](https://docs.slack.dev/reference/block-kit/blocks/container-block) |
| Context | `Context`, a Row of Text / Icon / Image, `Text` caption | full | [context-block](https://docs.slack.dev/reference/block-kit/blocks/context-block) |
| Context actions | `ContextActions`, standalone `FeedbackButtons` / `IconButton` | full in messages; ordinary buttons elsewhere | [context-actions-block](https://docs.slack.dev/reference/block-kit/blocks/context-actions-block) |
| Data table | `DataTable` (pagination, native sort and filter, `raw_number`, link cells, `action_cell`) | full in messages; table or monospace grid elsewhere | [data-table-block](https://docs.slack.dev/reference/block-kit/blocks/data-table-block) |
| Data visualization | `DataVisualization` (pie, bar, area, line) | full in messages (≤2 per message); text chart otherwise | [data-visualization-block](https://docs.slack.dev/reference/block-kit/blocks/data-visualization-block) |
| Divider | `Divider` | full | [divider-block](https://docs.slack.dev/reference/block-kit/blocks/divider-block) |
| File | `File {url, name}` | **none**: apps cannot add file blocks ("You can't add this block to app surfaces directly"); rendered as a link line | [file-block](https://docs.slack.dev/reference/block-kit/blocks/file-block) |
| Header | `Header`, `Text` h1 / h2 or `# x` | full | [header-block](https://docs.slack.dev/reference/block-kit/blocks/header-block) |
| Image | `Image` (URL or `slackFile`), image galleries | full | [image-block](https://docs.slack.dev/reference/block-kit/blocks/image-block) |
| Input | `TextField`, `ChoicePicker`, `Slider`, `DateTimeInput`, `Select`, `FileInput` | full | [input-block](https://docs.slack.dev/reference/block-kit/blocks/input-block) |
| Layout | `Layout`; `Row` under the Slack catalog (`weight` → width narrow / standard / wide, `justify` → horizontal alignment) | partial: no `fallback` array is sent, so clients without layout support show only the notification text; mobile stacks items; Slack has no vertical alignment | [layout-block](https://docs.slack.dev/reference/block-kit/blocks/layout-block) |
| Markdown | `Markdown`, multi-line `Text` with lists / tables / code | full in messages (12,000 chars); mrkdwn sections elsewhere and inside layouts | [markdown-block](https://docs.slack.dev/reference/block-kit/blocks/markdown-block) |
| Plan | `Plan` (+ streaming) | full in messages | [plan-block](https://docs.slack.dev/reference/block-kit/blocks/plan-block) |
| Rich text | `RichText`: sections, nested lists with offset, quotes, preformatted with language, bold / italic / strike / code, links, emoji, user / user group / channel mentions, broadcasts, dates, colours | full | [rich-text-block](https://docs.slack.dev/reference/block-kit/blocks/rich-text-block) |
| Section | `Section` (text, fields, accessory, expand), `Text` | full | [section-block](https://docs.slack.dev/reference/block-kit/blocks/section-block) |
| Table | `Table` (align, wrap, `raw_number`) | full in messages (one per message); monospace grid otherwise | [table-block](https://docs.slack.dev/reference/block-kit/blocks/table-block) |
| Task card | `TaskCard` (+ streaming) | full in messages | [task-card-block](https://docs.slack.dev/reference/block-kit/blocks/task-card-block) |
| Video | `Video {embed: true}` | partial: opt-in; the app needs `links.embed:write` and the URL on its unfurl domains; a link with the thumbnail otherwise | [video-block](https://docs.slack.dev/reference/block-kit/blocks/video-block) |

### Elements

| Block Kit element | A2UI component / prop | Status | Doc |
|---|---|---|---|
| Button (primary, danger, url, confirm) | `Button` `variant`, `extensions.slack.style` / `confirm`, `openUrl` action | full | [button-element](https://docs.slack.dev/reference/block-kit/block-elements/button-element) |
| Checkboxes | `CheckBox`, multi `ChoicePicker` (≤5 options) | full | [checkboxes-element](https://docs.slack.dev/reference/block-kit/block-elements/checkboxes-element) |
| Date, time, datetime pickers | `DateTimeInput` | full | [date-picker-element](https://docs.slack.dev/reference/block-kit/block-elements/date-picker-element) |
| Email, URL, number, plain-text, rich-text inputs | `TextField` (`inputType`, `variant`) | partial: rich-text input only in modals and App Home (Slack rejects it in messages with `unsupported element: rich_text_element`); messages get a multiline plain-text input | [plain-text-input-element](https://docs.slack.dev/reference/block-kit/block-elements/plain-text-input-element) |
| Feedback buttons | `FeedbackButtons` | full | [feedback-buttons-element](https://docs.slack.dev/reference/block-kit/block-elements/feedback-buttons-element) |
| File input | `FileInput` | full (modals only, Slack restriction; needs `files:read`) | [file-input-element](https://docs.slack.dev/reference/block-kit/block-elements/file-input-element) |
| Icon button | `IconButton` (trash, the only icon Slack offers) | full | [icon-button-element](https://docs.slack.dev/reference/block-kit/block-elements/icon-button-element) |
| Image | `Image` in Context, Section accessory, Card icon / hero | full | [image-element](https://docs.slack.dev/reference/block-kit/block-elements/image-element) |
| Overflow menu | `Overflow`; crowded rows of borderless Buttons | full | [overflow-menu-element](https://docs.slack.dev/reference/block-kit/block-elements/overflow-menu-element) |
| Radio buttons | single `ChoicePicker` (≤5 options) | full | [radio-button-group-element](https://docs.slack.dev/reference/block-kit/block-elements/radio-button-group-element) |
| Select menus (static, external, users, conversations, channels) | `Select`, `ChoicePicker` (>5 options) | full (external options are served from the component's options on `block_suggestion`) | [select-menu-element](https://docs.slack.dev/reference/block-kit/block-elements/select-menu-element) |
| Multi-select menus (all five) | `Select {multi: true}` | full | [multi-select-menu-element](https://docs.slack.dev/reference/block-kit/block-elements/multi-select-menu-element) |
| Workflow button | `WorkflowButton` | partial: needs a Workflow Builder link trigger (`https://slack.com/shortcuts/Ft…/…`; Slack checks it at post time); any other URL, and every `safe` render, becomes a link button with a warning; Slack runs the workflow, so the agent gets no event | [workflow-button-element](https://docs.slack.dev/reference/block-kit/block-elements/workflow-button-element) |

### Composition objects

| Object | Where | Status | Doc |
|---|---|---|---|
| Confirmation dialog | Button (`extensions.slack.confirm`), IconButton, Overflow, Select | full | [confirmation-dialog-object](https://docs.slack.dev/reference/block-kit/composition-objects/confirmation-dialog-object) |
| Conversation filter | `Select.filter` | full | [conversation-filter-object](https://docs.slack.dev/reference/block-kit/composition-objects/conversation-filter-object) |
| Dispatch action configuration | inputs that other components read (live re-render) | full | [dispatch-action-configuration-object](https://docs.slack.dev/reference/block-kit/composition-objects/dispatch-action-configuration-object) |
| Option, option group | `ChoicePicker.options`, `Select.options` / `optionGroups` | full | [option-object](https://docs.slack.dev/reference/block-kit/composition-objects/option-object) |
| Text object | everywhere (plain_text / mrkdwn) | full | [text-object](https://docs.slack.dev/reference/block-kit/composition-objects/text-object) |
| Trigger / workflow object | `WorkflowButton.url` / `inputs` | full | [trigger-object](https://docs.slack.dev/reference/block-kit/composition-objects/trigger-object) |
| Slack file object | `Image` `extensions.slack.slackFile` | full | [slack-file-object](https://docs.slack.dev/reference/block-kit/composition-objects/slack-file-object) |
| Slack icon object | `Card.slackIcon` | full | [slack-icon-object](https://docs.slack.dev/reference/block-kit/composition-objects/slack-icon-object) |

Totals over the 44 items above plus streaming: **37 full, 7 partial** (Alert, Auth provider,
Layout, Video, rich-text input, Workflow button, streaming), **1 none** (File block).

### Streaming

A surface whose root is a `Plan` (plan mode) or `TaskCard` (timeline mode), posted in a thread,
streams with [`chat.startStream`](https://docs.slack.dev/reference/methods/chat.startStream).
The first render starts the stream with `plan_update` / `task_update` chunks; later
`updateDataModel` / `updateComponents` calls append only the tasks that changed
([`chat.appendStream`](https://docs.slack.dev/reference/methods/chat.appendStream)); the stream
stops ([`chat.stopStream`](https://docs.slack.dev/reference/methods/chat.stopStream)) once every
task is `complete` / `error`, when the surface is deleted, or after 9 minutes (Slack closes
streams at 10). Without streaming methods on the client, outside a thread, or on any stream error
the plan is posted and edited with `chat.update`, throttled to one edit per second per message.
Status: partial, verified against fakes only. `SurfaceManager(..., streaming=False)` turns it off.

### What comes back to the agent

| Interaction | Event |
|---|---|
| Button, Card action, Overflow option, IconButton | `action` with the Button's resolved `event.context` |
| DataTable row button | `action` with the row as scope (`{"@path": "key"}` reads that row) and `rowIndex` |
| FeedbackButtons | `action` with `feedback: "positive"` or `"negative"` |
| AuthProvider Connect / Disconnect | `action` with `provider` and `op` |
| Modal Submit | the primary Button's `action` after `@checks` pass (`response_action: errors` otherwise) |
| Inputs, selects, file input | written into the data model at their bound path and sent with the next action (bind them in `event.context`, or set `sendDataModel`) |
| Functions no catalog implements | `callAgentFunction`; answer with `agentFunctionResponse` |

## Getting agents to actually use it

A renderer nobody calls is useless. Models fall back to text unless three things hold: they know
the tool exists on every turn, they know *when* a card beats text, and the tool is in the list
they actually see.

**1. Put the "when" in the system prompt.** `agent_guidance(compact=True)` (≤3,500 chars,
[`prompts/agent_guidance_compact.md`](src/a2ui_blockkit/prompts/agent_guidance_compact.md)) is
written for that. Its core:

```text
Send a card when the reply is:
- a choice or approval (2-5 options, confirm a risky step) -> Card with action Buttons;
- a request for several values -> a form + one primary Button;
- a comparison or numbers -> DataTable / Table, DataVisualization;
- multi-step work -> Plan with tasks bound to the data model, updated as you go;
- an alert or status -> Card / Section with a status emoji (Alert in modals);
- several items to browse -> Carousel of Cards.
Answer in plain text for facts, explanations, prose, chat, or a single yes/no you can just ask.
Never post a card that only repeats your text; update the existing card instead of posting a new one.
```

**2. Keep the tools visible.** Register `RENDER_SCHEMA` and `CAPABILITIES_SCHEMA` as ordinary
tools on every turn in Slack sessions. Hosts with lazy / deferred tool discovery (tool search)
hide tools until the model searches for them, and a model that does not know a card is possible
never searches. If your host defers them anyway, the system-prompt snippet must name the tool
and say how to reach it; the tool description starts with a keyword-rich sentence ("Post
interactive Slack cards: buttons, forms, tables, charts.") because deferred-tool listings often
show only the first sentence.

**3. Give the full guide on demand.** `a2ui_capabilities` returns `agentGuidance`
([`prompts/agent_guidance.md`](src/a2ui_blockkit/prompts/agent_guidance.md)): the when / when-not
table, an authoring cheat-sheet and four recipes (approval card, comparison table + chart,
multi-field form, progress plan). Every recipe is rendered and linted in the test suite.

| Host | How |
|---|---|
| Hermes Agent | [hermes-a2ui-slack](https://github.com/kimjisub/hermes-a2ui-slack) adds the compact guide as a system-prompt section for Slack sessions (setting `agent_guidance`, on by default). |
| MCP (Claude Code, …) | `examples/mcp_server.py` passes the compact guide as the server `instructions`, which MCP clients add to the model's context. |
| Your own loop / Bolt app | Append `agent_guidance(compact=True)` to the system prompt of Slack sessions and send both tool schemas every turn. |

Cheat-sheet (the full one is in the guide):

```json
{"version": "1.0", "createSurface": {"surfaceId": "s1",
  "catalogId": "https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json",
  "dataModel": {"id": 7},
  "components": [
    {"id": "root", "component": "Card", "title": "Approve invoice #7?", "actions": ["ok"]},
    {"id": "ok", "component": "Button", "child": "ok_l", "variant": "primary",
     "action": {"event": {"name": "approve", "context": {"id": {"@path": "/id"}}}}},
    {"id": "ok_l", "component": "Text", "text": "Approve"}]}}
```

The press comes back as `[A2UI action] surface=s1 action=approve context={"id":7}`.

## Limits and fallbacks

Every limit in `src/a2ui_blockkit/blockkit.py` cites its reference page. The renderer clips text,
cuts lists (with a warning in the tool reply) and keeps interactive blocks first when a message
exceeds 50 blocks (100 in modals and App Home; layout and container children count). When Slack
rejects a payload (`invalid_blocks` and similar), the renderer first reads the json-pointers in
`response_metadata.messages` and replaces only the elements they name, then retries once: an image
Slack could not download becomes its alt text (an image accessory or card hero image is dropped), a
video whose thumbnail failed becomes a link, a refused workflow trigger becomes a link button, a
`rich_text_input` becomes a multiline plain-text input (`a2ui_blockkit.repair`). Refused URLs are
remembered on the surface record and stripped from later edits up front. If there is no usable
pointer or the retry is refused too, the surface is re-rendered once in `safe` mode with classic
blocks only and stays in that mode. Slack downloads every image URL when the message is posted, so
an unreachable image would otherwise sink the whole card.

## Verification status

Every component has a golden Block Kit fixture in `tests/golden/` and passes `lint_blocks`;
interaction flows run against fake Slack clients. The test suite never calls the real Slack API.

`scripts/live_post_goldens.py` is the live acceptance check: it posts every message golden
(`modal_*` are views and are skipped) to a real channel with `chat.postMessage` and records Slack's
answer per fixture in `results.json`:

```bash
SLACK_BOT_TOKEN=xoxb-... python scripts/live_post_goldens.py --channel C0123456789 [--thread-ts 1700000000.000100]
```

The 0.1.0 goldens were posted on 2026-12-09: 26 of 29 accepted and rendered natively in the
desktop client. The three rejections — `rich_text_input` in a message, a made-up workflow trigger
URL, an image URL Slack could not download — are what 0.1.1 fixes (above). Fixture images are real
public Block Kit template images, and the fixtures carry no initial user / channel ids (made-up ids
render as empty chips; hosts pass real ones). Still verified only against fakes: modals, App Home
publishing, nested `views.push`, external-select `block_suggestion`, button and input round trips,
and the `chat.startStream` / `appendStream` / `stopStream` flow.

## Development

```bash
python -m pytest -q tests                                             # Python 3.11+
A2UI_UPDATE_GOLDEN=1 python -m pytest -q tests/test_slack_blocks.py   # after an intended output change
```

License: MIT. Vendored A2UI files are Apache-2.0 (see `src/a2ui_blockkit/_vendor/README.md`).
