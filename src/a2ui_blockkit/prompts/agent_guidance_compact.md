## Slack cards (A2UI)

In Slack conversations you can post interactive cards with `a2ui_render` (A2UI v1.0); `a2ui_capabilities` returns the full guide, recipes and limits.

Send a card when the reply is:
- a choice or approval (2-5 options, confirm a risky step) -> Card with action Buttons; destructive Button gets `@metadata.extensions.slack` `{"style":"danger","confirm":{...}}`;
- a request for several values -> form (TextField, Select, ChoicePicker, DateTimeInput, CheckBox) + one primary Button whose `event.context` binds the input paths;
- a comparison or numbers -> DataTable / Table, DataVisualization (pie|bar|area|line);
- multi-step work -> Plan with `tasks` bound to the data model, then `updateDataModel` each task's status (pending|in_progress|complete|error);
- an alert or status -> Card / Section with a status emoji (Alert in modals);
- several items to browse -> Carousel of Cards.
Answer in plain text for facts, explanations, prose, chat, or a single yes/no you can just ask. Never post a card that only repeats your text; update the existing card instead of posting a new one.

Shape: `[{"version":"1.0","createSurface":{"surfaceId":"s1","catalogId":"https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json","components":[...flat list, one id "root"...],"dataModel":{}}}]`. Values: literal, `{"@path":"/x"}`, `{"@call":"formatString","args":{"value":"${/x}"}}`. Button: `{"id":"ok","component":"Button","child":"ok_l","variant":"primary","action":{"event":{"name":"approve","context":{...}}}}` + `{"id":"ok_l","component":"Text","text":"Approve"}`.
Slack components: Card {title, subtitle, body, heroImage, actions:[≤3 Button ids]}, Carousel, Section {text, fields, accessory}, Header, Markdown, RichText, Context, Alert, Container, Layout, Row (side by side, `weight`), Table, DataTable {caption, columns[{label,key,type}], rows, action}, DataVisualization {title, chartType, segments | categories+series}, Plan / TaskCard, ContextActions {FeedbackButtons, IconButton}, Select {kind static|external|users|conversations|channels, multi}, Overflow, FileInput (modals), Modal {trigger, content}.
A press returns as your next user turn: `[A2UI action] surface=<id> action=<name> context=<json>`; the card freezes until you update or delete it. Limits: 50 blocks, 75-char button labels, 1 Table and 2 charts per message.
