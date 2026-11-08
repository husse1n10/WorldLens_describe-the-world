# v0.5.0 interface guide

The browser interface now uses three destinations instead of a single long page. The existing FastAPI, WebRTC, SQLite/MySQL, static JavaScript and local-model architecture remains intact.

## Design

White surfaces sit on a soft gray background (`#F5F6FA`), with indigo actions (`#4F46E5`), dark text (`#17243B`), readable secondary text (`#566177`), and consistent borders (`#DCE1EB`). The body type is 16px on desktop and 18px on narrow screens. Larger text increases the root size. Controls are at least 48px tall, with visible keyboard focus. Touch navigation moves to the bottom on phones; the laptop keeps navigation in the header.

- **Live:** camera or protected viewer, capture options, source selection, question input, answer, evidence time and speech controls. The laptop places camera and conversation side by side. Phones stack them.
- **Memory:** separate Frames and Past questions views with actual counts and explicit limits of 12 frames / 50 questions. Selecting a ready frame returns to Live and focuses the question field.
- **Settings:** device role, automatic speech, larger text, processing/voice/face-model availability, retention and a plain-language explanation of stop versus delete.
- **Connection:** collapses after a successful connection. The input clears, while the token remains only in current-tab JavaScript memory.
- **Permission:** native modal dialog, explicit agreements, visible validation, cancel/Escape handling, and permission narration that stops when the dialog closes.

## Interaction and correctness changes

Memory uses keyed DOM records and object URLs. Polls keep existing images and buttons, fetch only missing images with a bounded retry count, release URLs when cards are removed, and reject late work after session changes. Past questions keep their existing nodes when new answers arrive. Answer replay still validates server consent and expiry, using the saved answer language.

A failed deletion keeps its session identifier and a retry control; a new session cannot silently replace that pending deletion. Revoked polling responses invalidate pending questions. Microphone permission and recorder startup failures stop or discard their tracks. A failed dashboard session-list refresh no longer rolls back an otherwise successful connection.

No numeric fake progress meter is shown. Pending analysis is described honestly; initial local model processing can still take minutes. A missing face model disables publisher startup, while an allowed stopped session can still be opened as dashboard memory.

## Preserved boundaries and next work

The v0.4.2 models and safeguards are retained. AI accuracy and speed are not improved by this redesign. No new API endpoint, dependency, build tool, external font, tracking script or database table is introduced. The API/health release version is 0.5.0; schema version remains 4 and the answer-policy revision remains `evidence-0.4.2`.

English/French answer support is unchanged. Logical CSS spacing and auto-direction user content provide groundwork for future Arabic work; this is not a translated Arabic interface or a validated RTL release. A complete Arabic milestone still needs UI strings, model/OCR/voice decisions, translation and RTL acceptance tests.

The Flutter app is retained unchanged. Further backlog: Windows/Samsung acceptance, original F01–F04 image cases, measured CPU latency and retrieval quality, optional history pagination, live option changes through an explicitly validated endpoint, and a later Flutter design pass.
