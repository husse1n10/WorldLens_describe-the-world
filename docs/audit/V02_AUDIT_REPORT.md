# Code and architecture audit — v0.2

Testing: 2026-10-03 UTC. Final packaging: 2026-10-04 UTC. Scope: recovered Flutter/FastAPI/MySQL source, failure handling, security boundaries, organization, tests and packaging. This is an engineering review, not a penetration test or accessibility certification.

**Verdict:** suitable architecture for the current academic prototype and 16 GB/no-GPU laptop. Not production-complete or proven as a mobility aid. Real-model/device acceptance and the professor's PDF remain required.

## Findings and corrections

| ID | Priority | Finding | Correction / evidence |
|---|---|---|---|
| A01 | High | Concurrent sessions could exceed global queue capacity | Atomic admission lock in MySQL; 12 simultaneous submissions tested against limit eight |
| A02 | High | Blocking database work in async routes; sessions spanning remote requests | Threaded repository operations with short owned sessions; health responsiveness test |
| A03 | High | Authentication happened after potential upload parsing | Authenticate in middleware before reading bodies; invalid/oversize unauthorized request tests |
| A04 | High | Weak prefix-based provider URL validation | Parsed HTTPS/loopback validation; rejects embedded credentials, query/fragment and invalid ports |
| A05 | High | Nested model fields/booleans could be silently coerced or ignored | Strict schemas including nested observations/signs; malformed-output tests |
| A06 | Medium | Unbounded provider buffering and per-operation-only timeout | Stream limits and total deadline; oversize/slow-stream tests |
| A07 | Medium | Truncated WAV payload could pass header checks | Verify actual PCM frame bytes before transcription |
| A08 | Medium | History/selection responses could cross backend or query changes | Generation guards and latest-query wins; mobile race tests |
| A09 | Medium | Repeat Save taps could overlap | Per-item mutation guard; regression test |
| A10 | Medium | Cleanup could delete a file before DB commit, or leave crash orphans | Commit first; bounded cleanup and aged orphan sweep |
| A11 | Medium | Model/revision changes could mix job/question provenance | Reject mismatched configured identity; tests for queued jobs and questions |
| A12 | Medium | Settings card failed Flutter Material ancestry checks | Material-backed card; large-text regression test |
| A13 | Medium | Some sign text was omitted unless repeated in readable_text | Always render returned sign text and meaning; explicit widget regression |
| A14 | Medium | No operational audit trail | Rotating JSON Lines log, route templates, generated IDs; privacy/rotation tests |
| A15 | Medium | Release configuration inherited debug signing | Removed debug signing fallback; private release signing still required |
| A16 | Low | Large Flutter source mixed multiple screens | Separate assistant/history/settings modules; backend repository/request/audit modules |
| A17 | Low | Dependency installer in prior test environment was outdated | Update audit-environment pip; repeat dependency scan |

## Automated evidence

Machine-readable results are in [`audit/RELEASE_RESULTS.json`](RELEASE_RESULTS.json). Actual saved outputs are under [`audit/evidence/`](evidence/) in the ZIP. Historical baseline failures remain clearly separate from the final results.

| Check | Result | Evidence |
|---|---|---|
| Backend + real MySQL, Python 3.12.14 / MySQL 8.4.11 | **66 passed**, zero skips, one test-client deprecation warning | `evidence/backend-tests.txt` and `.xml` |
| Same suite, Python 3.13.15 / MySQL 8.4.11 | **66 passed**, zero skips, same warning | `ADDITIONAL_CHECKS.md` |
| Backend statement coverage | **92.42%**, 634 of 686 statements | `evidence/backend-coverage.json` |
| Flutter 3.47.6 / Dart 3.13.5 normal suite | **19 passed**, one optional preview test skipped | `evidence/flutter-tests.txt` |
| Optional screen-rendering test, run separately | **1 passed**, four screens visually reviewed | `ADDITIONAL_CHECKS.md`; screenshots under `docs/previews/` |
| Flutter static analysis | No issues found | `ADDITIONAL_CHECKS.md` |
| Python Ruff / Bandit | Checks passed / zero security findings in app and backend scripts | `evidence/ruff.txt`, `evidence/bandit.json` |
| Python final advisory scan | **60 packages**, zero known advisory hits | `ADDITIONAL_CHECKS.md`; earlier 59-package JSON retained |
| Dart advisory scan | **96 hosted packages**, zero known advisory hits | `ADDITIONAL_CHECKS.md` |
| Final Android ARM64 debug APK | **Build failed resolving Gradle Kotlin DSL plugin 6.4.2; no APK included** | `ADDITIONAL_CHECKS.md` |

Evidence paths in this table are relative to `docs/audit/` unless otherwise stated. There are **86 distinct passing automated cases** (66 backend + 19 Flutter + 1 preview). The Python 3.13 rerun adds compatibility evidence, not another 66 distinct cases. All checks ran on Linux; no Windows or physical-phone execution is claimed.

The core backend/Flutter reports and coverage were saved before workspace maintenance. Some later raw files were removed by that maintenance. `audit/ADDITIONAL_CHECKS.md` honestly records their results from the actual tool outputs retained in this conversation; it is a result record, not a recreated raw log. The source under test was recovered from its verified saved checkpoint without application-code changes.

Gradle itself was downloaded and its official SHA-256 verified; plugin resolution still failed in this execution environment. An earlier transient Android build is not counted as verification of the final archive. Follow the Windows guide to complete the remaining local build gate.

Scans are point-in-time advisory checks, not proof of complete security. They do not cover every native Android/iOS dependency, SDK, server installation or remote service.

Tests cover authentication, body limits, timestamps, image format/dimensions/orientation, schema validation, queues, idempotency, concurrent admission, provider errors/deadlines, question provenance, speech contracts, save/search/delete/cascades, retention, worker startup/recovery, audit privacy/rotation, stale mobile responses and accessibility layouts.

Code coverage measures executed backend statements, not model quality. Mock speech bytes are protocol fixtures, not proof of playable audio. Automated accessibility tests cover rendered states; they do not replace TalkBack and user testing.

## Remaining limitations

- No real VLM/STT/TTS calls or measured recognition accuracy; credentials were not provided.
- No physical camera/microphone/TalkBack/battery testing, iOS build or Windows machine validation.
- A restriction-sign assertion cannot establish boundary crossing or safe navigation.
- One shared app token; no multi-user isolation, public deployment or production signing.
- No CLIP embeddings, temporal video analysis, detector boxes, Arabic evaluation or voice-only commands.
- Approximate retention while the worker runs; session metadata is not pruned. Saved data can grow without a storage quota.
- No full upload-resume UX, repeated-alert cooldown or complete backup/restore exercise.
- One API process supported; audit writer and interactive limiter are process-local.
- Future schema changes need migrations; `create_all` only handles this additive upgrade.
- Starlette TestClient emits an httpx deprecation warning. It does not fail the tests, but the test client should be migrated when updating dependencies.

## Operational audit log

Path: `backend/logs/audit.jsonl`; active file plus five approximately 1 MB backups. Includes timestamp, event, generated request ID, method, route template, status, duration and job identifiers/outcomes. Excludes request bodies, image/audio bytes, prompts, search terms, tokens and raw URLs. Run Uvicorn with `--no-access-log`. This is a local diagnostic trail, not an immutable compliance ledger.

## Completion

Approximately **65%** of provisional scope is complete; see `PROJECT_STATUS.md` for the weighted calculation. Reassess after the PDF and real-device/model evaluation.
