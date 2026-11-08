# Architecture review — v0.3

The design is appropriate for your academic prototype and laptop. It is not a “perfect” or production-complete architecture. It keeps the expensive inference remote and avoids services your current workload does not need.

```mermaid
flowchart TD
    A["Flutter mobile app"] --> P["Local camera preview"]
    A --> B["FastAPI request controls"]
    B --> D["MySQL jobs and history"]
    B --> M["Private JPEG files"]
    D --> W["Single queue worker"]
    W --> V["Remote VLM"]
    W --> D
    B --> V
    B --> S["Remote speech services"]
```

This is live camera preview plus periodic **still-image analysis**, not continuous server video streaming or temporal video understanding. Confirm that distinction against the professor's PDF.

## Organization

| Component | Responsibility |
|---|---|
| `mobile/lib/app.dart` | Theme, navigation and app-level audio/lifecycle |
| `mobile/lib/live_page.dart` | Camera permission, preview, capture and foreground timer |
| `mobile/lib/screens/` | Assistant, history and settings |
| `mobile/lib/store.dart` | Application state and stale-response/overlap guards |
| `mobile/lib/api.dart` | Authenticated HTTP requests and timeouts |
| `mobile/lib/models.dart`, `widgets.dart`, `ui.dart` | Models and shared accessible result display |
| `mobile/lib/observation_panel.dart` | Evidence, uncertainty, task results and RTL observations |
| `mobile/lib/commands.dart`, `voice_input.dart` | Deterministic command parsing and bounded push-to-talk |
| `mobile/lib/feedback_policy.dart`, `strings.dart` | Repeat suppression, haptic decisions and core translations |
| `backend/app/main.py` | App lifecycle and route wiring |
| `backend/app/repository.py` | Short transactions and file-backed admission |
| `backend/app/models.py`, `schema_upgrade.py` | MySQL schema and explicit additive v0.3 migration |
| `backend/app/assistance.py` | Localized observation messages and speech selection |
| `backend/app/worker.py` | Claims, leases, recovery, completion and retention |
| `backend/app/providers.py` | VLM/STT/TTS adapters, timeout and response-size limits |
| `backend/app/media.py`, `schemas.py` | Image normalization and strict result/request schemas |
| `backend/app/middleware.py`, `audit.py` | Pre-body authentication, request limits, metadata audit |
| `backend/app/config.py` | Validated environment settings and secrets |

## Capture workflow

1. The phone captures only on user action or its foreground timer. Preview stays local.
2. A generation-aware gate permits one in-flight capture; a UUID identifies the logical request.
3. The backend authenticates before body parsing. Bodies are capped at 7 MiB; four simultaneous mutating HTTP requests are admitted.
4. JPEG/PNG/WebP inputs are capped at 6 MiB and 20 million decoded pixels. EXIF orientation is applied, metadata stripped and output resized to at most 1280 pixels.
5. A seeded MySQL queue-control row serializes admission. Session locking and unique indexes enforce idempotency and one active job per session. At most eight queued/running jobs are allowed globally.
6. The server writes a UUID-named JPEG, commits the job and returns HTTP 202. A failed commit removes its file.
7. A worker claims a job using an InnoDB locking read and releases the transaction before remote inference.
8. Scan options (task, target, language, signal opt-in) travel with each job and participate in idempotency. Strict schema validation rejects malformed output. Failure is stored as failure, never as a successful empty result.
9. Flutter polls, retrieves the corresponding image and displays descriptions, object details, sign text/meanings, restrictions and limitations, with capture time. Structured findings add category, visible evidence, uncertainty, state and position; deterministic presentation enriches validated fields.

Automatic capture waits for analysis to finish, then waits the selected interval (default 60 seconds). It stops when leaving Live or backgrounding the app. There is no automatic upload retry/resume UX yet; a lost response can leave a job running until it completes or expires.

## Data model

```mermaid
erDiagram
    CAPTURE_SESSIONS ||--o{ ANALYSES : contains
    ANALYSES ||--o{ QUESTIONS : grounds
    CAPTURE_SESSIONS {
        string id PK
        datetime created_at
    }
    ANALYSES {
        string id PK
        string session_id FK
        string request_id
        string active_session_id UK
        string status
        string image_path
        string image_sha256
        json request_options
        json result
        text search_text
        boolean saved
    }
    QUESTIONS {
        string id PK
        string analysis_id FK
        text question
        text answer
    }
```

`queue_control` is an operational singleton row. MySQL stores metadata, model/revision labels, results and questions; JPEGs live in private files. Model revision is declared configuration, not proof of the remote provider's exact weights. UUIDs are identifiers, not authorization boundaries.

History uses escaped, parameterized text matching over descriptions, objects, readable text, signs, structured finding evidence and object targets. The app shows up to 100 matching saved captures. No vector index or CLIP embeddings exist yet.

## Reliability and resource use

Blocking database/file work called from async routes runs in threads. Repository functions own their sessions; no database transaction remains open during remote inference. Normal synchronous routes run in FastAPI's thread pool.

Queued captures older than three minutes fail as stale. Interrupted jobs fail after their lease expires. Model configuration changes invalidate queued jobs and questions on incompatible old captures. Interactive question/transcription/speech calls are serialized alongside the scene worker. Provider calls have a total timeout as well as operation timeouts; JSON responses are capped at 256 KiB and speech at 8 MiB while streaming.

Unsaved completed/failed captures expire after the configured period (24 hours by default), while saved captures remain until deletion. Cleanup runs about once a minute between jobs, removes up to 200 expired records per pass, deletes media after database commit, and sweeps unreferenced JPEGs older than one hour. Expiry is approximate and requires the worker to run. Capture-session metadata is not pruned in this release.

## Accessibility and alert meaning

The UI provides semantic labels, text/target/contrast checks, scalable text, explicit demo labeling, error announcements and a speech stop control. Late network/audio results are discarded after relevant state changes. Device-level TalkBack/VoiceOver and microphone/camera lifecycle behavior still require physical testing.

Legacy sign objects create restriction alerts only when marked restrictive and not uncertain. New structured restriction/warning/obstacle/stair findings can also create caution observations, with their uncertainty retained. Door state and signal state are category-validated; closed does not imply locked. This is a model assertion, not calibrated confidence. A single image cannot prove boundary crossing, exact distance or a safe route. v0.3 adds session-scoped fingerprint cooldown, optional caution vibration, brief speech and a 60-second stale threshold. Blind-user and physical-device evaluation remain open. Findings describe a recorded camera view; they cannot support immediate navigation decisions.

## Deployment limits

Use one API process and one trusted user/team. A random shared bearer token grants access to the whole prototype database. Provider keys remain on the backend; the app token uses secure phone storage. Remote provider URLs require HTTPS except literal loopback development hosts and reject embedded credentials/query strings. Debug HTTP is for local development; release builds require HTTPS and private signing.

The rotating JSON Lines audit records timestamps, generated request IDs, method, route template, status, duration and job outcomes. It excludes images, questions, search text, credentials and raw URLs. It keeps one active file and up to five approximately 1 MB backups. It is an operational log, not tamper-evident compliance storage.

Public deployment still needs per-user authorization, quotas/rate limits, HTTPS ingress, durable storage, backup/restore, monitoring, secret rotation and explicit schema migrations. The audit writer and interactive lock are process-local. At larger scale, separate the worker and use shared coordination/object storage; Redis and microservices are unnecessary for today's prototype.

## Upgrade policy

v0.3 keeps the v0.2 queue-control table and adds nullable JSON `analyses.request_options`. Back up MySQL/media, stop the backend, temporarily grant CREATE/INDEX/REFERENCES/ALTER, and run `scripts/init_db.py`. It inspects the existing schema and issues an explicit additive ALTER only when the column is missing. Revoke DDL privileges afterward. Existing rows remain; old results use client defaults. This is a small version-specific migration, not a general migration engine. Do not run multiple upgrades concurrently.

## New task and voice flow

Describe/Read/Find all use a fresh captured frame. Find requires a bounded target string; arbitrary object names are supplied as data, not instructions. A 15-second push-to-talk recording goes to remote STT; known commands map locally to capture/read/find/repeat/stop. Ask AI keeps its separate selected-image question flow. Speech uses the stored result and optional fingerprint exclusions, not another vision call. Traffic messages are experimental and opt-in. See FEATURES_V03.md for precise language, stale-result and cooldown behavior.
