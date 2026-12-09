# Changelog

## 0.1.1

Fixes from posting every message golden to a real Slack workspace (26 of 29 were accepted).

### Fixed

- `TextField` with `inputType: rich_text` renders a multiline `plain_text_input` in messages;
  Slack rejects `rich_text_input` there (`unsupported element: rich_text_element`). Modals and App
  Home keep the rich-text input. `lint_blocks` flags `rich_text_input` on the message surface.
- `WorkflowButton` only emits `workflow_button` for a Workflow Builder link trigger
  (`https://slack.com/shortcuts/Ft…/…`, which Slack validates at post time); any other URL becomes a
  link button with a warning, and `safe` renders never emit `workflow_button`. `lint_blocks` flags
  other trigger URLs.
- When Slack refuses a card with `invalid_blocks`, `write_card` now reads the json-pointers in
  `response_metadata.messages` and replaces only the named elements (image -> alt-text context,
  video -> link, workflow button -> link button, rich-text input -> plain-text input), then retries
  once before the conservative re-render. Refused URLs are kept on the record
  (`blocked_urls`) and stripped from later edits up front. New module `a2ui_blockkit.repair`.

### Added

- `scripts/live_post_goldens.py`: posts every message golden to a channel / thread with
  `SLACK_BOT_TOKEN` and writes per-fixture results to `results.json`.

### Changed

- Golden fixtures use real public images (Block Kit template images, a real YouTube thumbnail)
  and no made-up initial user / channel ids.

## 0.1.0

First release, extracted from the Hermes plugin
[hermes-a2ui-slack](https://github.com/kimjisub/hermes-a2ui-slack) into a framework-agnostic
library.

### Added

- `SurfaceManager`, `Session`, the `SlackClient` / `SurfaceStore` / `AgentSink` / `Authorizer`
  protocols, `SlackSdkClient`, `slack_bolt` glue (`a2ui_blockkit.bolt.attach`), JSON-file and
  in-memory stores, tool schemas (`a2ui_render`, `a2ui_capabilities`), Bolt and MCP examples.
- The full A2UI v1.0 basic catalog (18 components, 14 functions, conformance suite), function RPC
  in both directions, `@checks`, tabs, modals, live bindings.
- Slack catalog covering every Block Kit block and element: Card, Carousel, Container, Layout
  (Rows render side by side, weights become widths), Section (fields, accessory), Header,
  Markdown, RichText, Context, ContextActions with FeedbackButtons / IconButton, Alert, Table,
  DataTable (pagination, sorting, row actions), DataVisualization (pie, bar, area, line),
  TaskCard and Plan, AuthProvider, File, Video, Select (static, external, users, conversations,
  channels; single and multi), Overflow, WorkflowButton, FileInput; confirmation dialogs and
  danger buttons. Each mapping cites its Block Kit reference page.
- Surfaces: messages, modals (`views.open` / `update` / `push` for nested modals), App Home
  (`views.publish`).
- Plan / TaskCard streaming through `chat.startStream` / `appendStream` / `stopStream`, with
  throttled `chat.update` as the fallback.
- Interactions routed back as A2UI actions: data-table row buttons (row scope + `rowIndex`),
  feedback polarity, auth-provider connect / disconnect, external-select options
  (`block_suggestion`).
- A2UI Composer Slack catalog id as an alias, including its Table and MarketSnapshot shapes and
  v0.9 spellings.
- `lint_blocks`: checks emitted Block Kit against the documented limits; every golden fixture is
  linted.
- Agent guidance: `prompts/agent_guidance.md` (when to send a card, cheat-sheet, recipes; returned
  by `a2ui_capabilities`) and a compact variant for system prompts.
