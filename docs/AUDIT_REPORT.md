# Engineering audit — v0.3

Date: 2026-10-04 UTC. Scope: Flutter/FastAPI/MySQL feature extension, regression tests, data-preserving upgrade, failure handling, static checks, rendered UI and source packaging.

**Verdict:** the architecture fits a single-user/trusted-team academic prototype on a 16 GB laptop without a GPU. It is organized into focused modules and keeps inference remote. It is not a perfect or production-complete architecture; model, physical-device and professor-PDF acceptance remain open.

## Current evidence

| Check | Result | Evidence relative to docs/audit/v03/ |
|---|---|---|
| Python 3.12.14 + MySQL 8.4.11 | **94 passed**, zero failures/skips; one test-client deprecation warning | evidence/backend-tests.txt and .xml |
| Backend statement coverage | **93.48%**, 788 of 843 statements | evidence/backend-coverage.json |
| Flutter 3.47.6 / Dart 3.13.5 | **35 passed**, one optional preview case skipped in normal run | evidence/flutter-tests.txt |
| Optional preview case, run separately | **1 passed**, seven rendered images | evidence/flutter-previews.txt; ../../previews/ |
| Flutter analyzer | No issues | evidence/flutter-analyze.txt |
| Ruff | All checks passed | evidence/ruff.txt |
| Bandit 1.9.4 | Zero findings in backend app/scripts | evidence/bandit.json |
| Installed Python package compatibility | No incompatible requirements | evidence/python-dependencies.txt |
| Provider-check CLI | Task/language flags and help generated; no real inference invoked | evidence/provider-check-help.txt |
| Android APK, Windows and real-phone execution | **Not verified for v0.3** | See open gates below |

There are **130 distinct passing cases** (94 backend + 35 Flutter + one preview). This count is not a quality or accessibility certification. Model and speech responses are mocked; synthetic photos/results do not measure real recognition or playable audio. The rendering check uses test fonts and synthetic data; Arabic was also checked for RTL direction in widget tests.

All current tests ran on Linux. Python 3.13 compatibility and dependency advisory scans in V02_RELEASE_RESULTS.json belong to the earlier v0.2 audit; they are not claimed as fresh v0.3 scans. Bandit and package compatibility checks are not vulnerability-database scans. The v0.2 Android build failed on Gradle dependency resolution; no new Android build success is claimed and no APK is bundled.

## New behavior and corrections

| ID | Change / finding | Evidence or boundary |
|---|---|---|
| V301 | Structured observations lacked typed state/evidence | 18 bounded categories; strict category/state/handle/signal validation; unknown and uncertainty retained |
| V302 | Tasks and languages needed capture provenance | MySQL request_options JSON participates in idempotency and is returned with history |
| V303 | Existing installations needed an additive migration | Explicit inspected ADD COLUMN; repeated migration preserves saved results, questions and image bytes |
| V304 | Find result could silently omit the target decision | Missing find status is a provider failure; not identified explicitly allows off-camera presence |
| V305 | Signal detail could repeat an unsafe instruction | Signal message uses constrained enums; additional free-form detail discarded; opt-in off by default |
| V306 | Full automatic speech could repeat suppressed observations | Falls back to brief when exclusions exist; manual full rereading remains available |
| V307 | Audio busy state ended when playback started | Busy state now remains until completion or explicit stop/error |
| V308 | Long status text could crowd the screen | Two visible lines with full live-region semantics label; large-text test |
| V309 | Editable command fields added additional scrollables | Tests now select the vertical list and scroll controls into view |
| V310 | Test data directory retained an orphan MySQL tablespace | Fresh disposable MySQL directory and session-scoped schema; per-test row reset; no application database involved |
| V311 | Language and feedback settings needed verification | Unicode upload, persisted settings, cooldown, demo/stale haptic suppression and RTL tests |
| V312 | Provider check only supported generic Describe | Opt-in CLI now supports mode, language, object target and traffic opt-in |

Other v0.3 additions: bounded push-to-talk, deterministic English/Arabic/French command parsing, shared voice-input widget, quality guidance, caution-first display, optional haptics, camera/status announcements and aged-result handling. See FEATURES_V03.md for exact behavior, localization limits and all supported observations.

Previously fixed protections remain under regression coverage: authentication before body parsing, image/audio limits, queue capacity and duplicate admission, short DB sessions, provider size/deadline handling, model provenance, question/image association, history/save races, retention/cascade deletion and audit privacy/rotation. Historical details are retained in audit/V02_AUDIT_REPORT.md and the original evidence directory.

## Architecture and operational limits

- One API process and one shared bearer token for a trusted team; no per-user data isolation or public deployment hardening.
- Phone-local preview plus periodic still images. It is not continuous temporal video analysis or an immediate obstacle detector.
- JSON metadata/results in MySQL; normalized JPEGs in private files. New options are nullable for backward compatibility; old captures remain readable.
- A hosted VLM handles descriptions, text and object requests. No training, GPU model weights, separate detector or CLIP index was added.
- Command matching is phrase-based. STT and TTS are optional provider contracts, with no deployed service or verified Arabic/French voice in this package.
- Fingerprint cooldown is session-scoped, sensitive to wording changes and not object tracking. Quality guidance depends on the model response.
- The traffic-question guard recognizes a limited phrase set. Prompting and validation do not guarantee that free-form model text is accurate or safe. Static images cannot determine physical boundary crossing or safe road crossing.
- Retention is approximate while the worker runs. Saved data has no quota; session metadata is not pruned. Full backup/restore remains untested.
- Migration is explicit and additive for v0.3, not a general schema-migration framework. Stop the server and run one migration process.

## Audit log

Runtime file: backend/logs/audit.jsonl, with five rotated backups of approximately 1 MB each. It records UTC timestamps, generated request IDs, route templates, HTTP status/duration and job identifiers/outcomes. Tests verify exclusion of request bodies, questions/search text, image/audio data, credentials and raw URLs. Run Uvicorn with --no-access-log. This is a local operational record, not a tamper-evident compliance ledger. Test outputs in this ZIP are evidence files; real user logs and media are excluded.

## Remaining release gates

1. Build/install the Android app on the user's physical phone and verify Windows setup.
2. Connect a compatible remote open-source VLM; measure recognition, false alarms, missed observations, schema success and latency on consented ground-truth examples.
3. Validate STT/TTS language and audio compatibility; test Stop/Repeat, lifecycle interruptions and no overlapping playback on hardware.
4. Execute TalkBack, large-text, haptic, camera, microphone, network-loss and sustained-use checks. Conduct supervised accessibility feedback after basic flows work.
5. Obtain the PDF and resolve actual-video, CLIP, restricted-zone and final submission requirements.

The provisional completion estimate is **about 70%**, explained in PROJECT_STATUS.md. It is an engineering estimate, not proof that 70% of model observations are correct.
