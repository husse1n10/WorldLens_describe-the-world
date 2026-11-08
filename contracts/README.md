# Generated v0.8.0 contracts

Run `python scripts/export_contracts.py` from backend to regenerate without contacting MySQL or AI services. `openapi.json` describes routes and request schemas; untyped response dictionaries are not a complete response contract. `scene-result.schema.json` describes the validated scene including optional local evidence. The provider strips local metadata from its requested raw VLM schema and discards model-generated provenance. `scan-options.schema.json` defines task/language options.

After validation, assistance.py enriches results with schema_version, language, scan_options, finding message/priority/fingerprint, alerts, quality guidance and find-result target/message. Those deterministic fields are not requested from the model. Real endpoint compatibility still needs the opt-in provider check.

## v0.8.0 Arabic text additions

These JSON additions retain API capability version 4, scene schema version 3 and database schema 4. Local questions/answers/speech remain English/French. The pre-existing `ar` option in the shared schema does not imply local Arabic output support.

| Field | Meaning |
|---|---|
| `ocr_evidence[].engine` | Adds `rapidocr-arabic` |
| `ocr_evidence[].model_revision` | Optional string identifying the Arabic models and preprocessing |
| `ocr_profile` | `latin` or `latin+` followed by the Arabic OCR revision; checked during OCR reuse |
| `text_translations[]` | Up to 30 records: `source_text`, `english`, chosen-language `text`, `language` (`en`/`fr`) and Arabic→English `model_revision` |
| `pipeline_revision` | Current local revision `evidence-0.8.0` |
| `/status.arabic_text_enabled` | Configuration flag, not model readiness or accuracy certification |

`readable_text` carries labeled English/French translations or uncertainty for Arabic; `ocr_evidence` retains raw text and uncalibrated scores. Arabic-containing lines with decimal digits receive uncertainty, without translation metadata or Arabic OCR lexical matching. Raw evidence can still be wrong. All fields share source consent, expiry and deletion. Existing frames are not rewritten.

Retrieval diagnostics add `translated_overlap` separately from direct `ocr_overlap`. A translation match is not English writing seen in the image. Remote models cannot supply trusted OCR/translation provenance. Browser display continues using `readable_text`; no RTL UI is added.

## Question history response additions

`POST /questions` and `GET /sessions/{id}/questions` now return the same question fields (the latter inside `items`). The request formats and `/status` schema version 4 remain compatible with the existing mobile client.

| Field | Meaning |
|---|---|
| `id` | Persisted question UUID, including when no image matches; never the old `unavailable` placeholder |
| `session_id` | The consented session that owns the question |
| `analysis_id` | Source image UUID, or `null` for no evidence |
| `question`, `answer` | Stored text |
| `language` | Saved request language; `null` for migrated answers whose language was never recorded |
| `outcome` | `answered`, `no_evidence`, or `needs_selection` |
| `created_at`, `expires_at` | UTC ISO timestamps |
| `captured_at` | Source capture timestamp, or `null` |
| `sources` | Source ID and capture timestamp, or an empty list |

The POST response also includes `mode`. History returns up to 50 unexpired questions, newest first, within the requested session. Source-backed answers cannot outlive their source. No-evidence and selection-needed messages expire after `CAPTURE_RETENTION_MINUTES` from the question time. Revocation deletes all kinds. `/speech-text` accepts their question UUID and checks current consent and expiry before returning text.

## v0.7.0 response additions

An ambiguous session question returns `outcome: needs_selection`, `analysis_id: null`, `sources: []`, and up to three `candidates`. Each candidate has `id`, `captured_at`, `expires_at`, and a description excerpt capped at 240 characters. These descriptions are stored model outputs, not verified facts. No answer model runs until the user chooses a frame or a later query resolves the ambiguity. Send the chosen `id` as `analysis_id` on the next POST; do not send `session_id` in that same request.

The choice message is persisted. Candidate lists are transient and are not returned with saved question history. A user revisiting history can select a retained frame in Memory, or repeat the session query. Never interpret `needs_selection` as an image-grounded answer. Existing native clients can display the message and select a Memory frame; the new inline buttons are browser-only.

`GET /status` adds `inference`, which is null when local stage instrumentation is unavailable. Otherwise it contains `busy` (the single model gate is occupied), `waiting` (queued model operations), and `stages`. Each observed stage has `state` (`loading`, `busy`, `ready`, or `error`) and `last_duration_ms` (null while running). Allowed stages are OCR, vision, embedding, translation, transcription, queue, and retrieval, using lowercase keys. `ready` describes the last successful stage call; it does not certify that all models are loaded or that inference is correct. Fields contain no request content or frame IDs. Schema capability version 4 and database schema 4 remain unchanged; response consumers must handle the new outcome.

## v0.4.2 evidence additions

Scene results may include `ocr_evidence` (text, engine score, four-point image coordinates, engine name/version) and `pipeline_revision`. `readable_text` remains for existing clients. Scores are uncalibrated engine scores. Remote model-generated metadata is discarded. Existing scene schema version 3 and API capability version 4 remain compatible; these fields are additive.

Find descriptions and speech use the normalized Find message. Misses/uncertainty have no claimed positions or raw negative detail. Existing stored frames are not rewritten.
