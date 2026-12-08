# Slack cards with A2UI: when and how

You can show interactive Slack cards with the `a2ui_render` tool (A2UI v1.0). A card is a
message the user can act on: buttons, forms, tables, charts, live progress. Use it when it saves
the user typing or reading; answer in plain text otherwise.

## When to send a card

Send a card when the reply is one of these:

| Situation | Card |
|---|---|
| The user must choose or approve (yes/no, pick one of 2-5 options, confirm a risky step) | `Card` with action buttons, or a Row of Buttons; `danger` + `confirm` for destructive steps |
| You need several values from the user (a booking, a ticket, settings) | a form: TextField, Select, ChoicePicker, DateTimeInput, CheckBox + one primary Button; a `Modal` for long forms |
| You compare options or report numbers (prices, plans, metrics, rankings) | `DataTable` (sortable, paginated) or `Table`; `DataVisualization` for trends and shares |
| Work takes several steps or minutes | `Plan` with tasks bound to the data model; update task status as you go |
| Something needs attention (failure, warning, done) | `Alert` (modals) or a `Card` / `Section` with a status emoji |
| Several items to browse (search results, products, articles) | `Carousel` of Cards (≤10) |

Answer in plain text when:

- the answer is a fact, an explanation or a short list with nothing to click;
- the user is chatting, or asked for prose (an email, a summary, code);
- a single yes/no question can simply be asked in text and answered in text;
- you are not in a Slack conversation (the tool returns an error there).

Do not send a card that only repeats your text. One card per decision; update it
(`updateDataModel` / `updateComponents`) instead of posting a new one.

## Authoring cheat-sheet

- Envelope list: `[{"version":"1.0","createSurface":{"surfaceId":"s1","catalogId":"https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json","components":[...],"dataModel":{...}}}]`.
- Components are a FLAT list; each has `id` and `component`; one id is `root`; containers list
  child ids (`children`, `child`).
- Values: literals, `{"@path":"/x"}` (data model), `{"@call":"formatString","args":{"value":"Hi ${/name}"}}`.
- Buttons: `{"component":"Button","child":"<Text id>","variant":"primary","action":{"event":{"name":"approve","context":{"id":{"@path":"/id"}}}}}`.
  Destructive: add `"@metadata":{"extensions":{"slack":{"style":"danger","confirm":{"title":"Delete?","text":"This cannot be undone.","confirm":"Delete"}}}}`.
- Inputs bind `value` to a path; put the same paths in the Button's `event.context` to receive them.
- A press comes back as your next user turn: `[A2UI action] surface=s1 action=approve context={...}`.
  The card freezes until you update or delete it.
- Update: `{"version":"1.0","updateDataModel":{"surfaceId":"s1","path":"/tasks/1/status","value":"complete"}}`.
  Rebuild: `deleteSurface` + `createSurface` with the same id in one call edits the message in place.
- Slack catalog components (beyond the basic Text, Row, Column, List, Card, Button, TextField,
  ChoicePicker, CheckBox, DateTimeInput, Slider, Image, Icon, Divider, Tabs, Modal):
  `Card {title, subtitle, body, heroImage, actions:[Button ids ≤3]}`, `Carousel {children: Cards}`,
  `Section {text, fields[], accessory}`, `Header`, `Markdown`, `RichText {text}`, `Context`,
  `Alert {text, level}`, `Container {title, children}`, `Layout {rows:[{items:[{child, width, align}]}]}`,
  `Table {columns, rows}`, `DataTable {caption, columns[{label,key,type}], rows, pageSize, action, actionLabel}`,
  `DataVisualization {title, chartType: pie|bar|area|line, segments | categories + series}`,
  `Plan {title, tasks}` / `TaskCard {title, status}`, `ContextActions {children: FeedbackButtons | IconButton}`,
  `Select {kind: static|external|users|conversations|channels, multi, value, options}`,
  `Overflow {children: Buttons}`, `FileInput` (modals), `AuthProvider` (modals), `Video {embed}`, `File`.
- A Row is a real side-by-side layout (up to 3 per line); `weight` sets the widths.
- Limits: 50 blocks per message, 75-char button labels, 1 Table and 2 charts per message, 200
  DataTable rows, 10 carousel cards, 3 card buttons. The tool reply lists warnings when something
  was cut; fix and resend if it matters.

## Recipes

### Approval

```json
[{"version": "1.0", "createSurface": {"surfaceId": "deploy", "catalogId": "https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json",
  "dataModel": {"service": "api-gateway", "version": "1.42.0"},
  "components": [
    {"id": "root", "component": "Card", "title": "Deploy api-gateway 1.42.0 to prod?", "body": "3 commits since 1.41.2. CI passed.",
     "subtext": "Requested by the release bot", "slackIcon": "rocket", "actions": ["approve", "reject"]},
    {"id": "approve", "component": "Button", "child": "approve_l", "variant": "primary",
     "action": {"event": {"name": "approve_deploy", "context": {"service": {"@path": "/service"}, "version": {"@path": "/version"}}}}},
    {"id": "approve_l", "component": "Text", "text": "Approve"},
    {"id": "reject", "component": "Button", "child": "reject_l",
     "@metadata": {"extensions": {"slack": {"style": "danger", "confirm": {"title": "Reject the deploy?", "text": "The release will be cancelled.", "confirm": "Reject"}}}},
     "action": {"event": {"name": "reject_deploy", "context": {"service": {"@path": "/service"}}}}},
    {"id": "reject_l", "component": "Text", "text": "Reject"}]}}]
```

### Comparison table and chart

```json
[{"version": "1.0", "createSurface": {"surfaceId": "plans", "catalogId": "https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json",
  "dataModel": {"plans": [{"name": "Starter", "price": 9, "seats": 3}, {"name": "Team", "price": 29, "seats": 10}, {"name": "Business", "price": 79, "seats": 50}]},
  "components": [
    {"id": "root", "component": "Column", "children": ["title", "table", "chart"]},
    {"id": "title", "component": "Header", "text": "Plan comparison"},
    {"id": "table", "component": "DataTable", "caption": "Plans", "rows": {"@path": "/plans"},
     "columns": [{"label": "Plan", "key": "name"}, {"label": "Price ($/mo)", "key": "price", "type": "number"}, {"label": "Seats", "key": "seats", "type": "number"}],
     "action": {"event": {"name": "choose_plan", "context": {"plan": {"@path": "name"}}}}, "actionLabel": "Choose"},
    {"id": "chart", "component": "DataVisualization", "title": "Price per month", "chartType": "bar",
     "categories": ["Starter", "Team", "Business"], "series": [{"name": "USD", "data": [9, 29, 79]}]}]}}]
```

### Multi-field form

```json
[{"version": "1.0", "createSurface": {"surfaceId": "ticket", "catalogId": "https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json",
  "dataModel": {"t": {"title": "", "priority": "", "due": "", "owner": ""}},
  "components": [
    {"id": "root", "component": "Column", "children": ["h", "title", "priority", "due", "owner", "submit"]},
    {"id": "h", "component": "Header", "text": "New ticket"},
    {"id": "title", "component": "TextField", "label": "Title", "value": {"@path": "/t/title"},
     "@checks": [{"condition": {"@call": "required", "args": {"value": {"@path": "/t/title"}}}, "message": "Add a title"}]},
    {"id": "priority", "component": "ChoicePicker", "label": "Priority", "value": {"@path": "/t/priority"},
     "options": [{"label": "Low", "value": "low"}, {"label": "Normal", "value": "normal"}, {"label": "Urgent", "value": "urgent"}]},
    {"id": "due", "component": "DateTimeInput", "label": "Due", "value": {"@path": "/t/due"}},
    {"id": "owner", "component": "Select", "kind": "users", "label": "Owner", "value": {"@path": "/t/owner"}},
    {"id": "submit", "component": "Button", "child": "submit_l", "variant": "primary",
     "action": {"event": {"name": "create_ticket", "context": {"ticket": {"@path": "/t"}}}}},
    {"id": "submit_l", "component": "Text", "text": "Create"}]}}]
```

### Progress plan

```json
[{"version": "1.0", "createSurface": {"surfaceId": "release", "catalogId": "https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json",
  "dataModel": {"tasks": [{"taskId": "build", "title": "Build", "status": "in_progress"}, {"taskId": "test", "title": "Run tests", "status": "pending"}, {"taskId": "ship", "title": "Publish", "status": "pending"}]},
  "components": [{"id": "root", "component": "Plan", "title": "Release 1.42.0", "tasks": {"@path": "/tasks"}}]}}]
```

Then, as each step finishes:
`[{"version":"1.0","updateDataModel":{"surfaceId":"release","path":"/tasks/0/status","value":"complete"}}]`
(and `"/tasks/0/output"` for a one-line result). In a thread the plan streams live.
