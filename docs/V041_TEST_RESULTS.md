# v0.4.1 — F03 question history

Validation date: 3 November 2026. Starting source: the supplied v0.4 ZIP. This patch was implemented in a separate working copy; the original upload was preserved.

## Change and acceptance evidence

Before the patch, asking a question in an empty consented session returned `id: unavailable`, and the history endpoint returned zero items. The new restart regression was run first and failed on that missing item.

Questions now belong to a session and may have no image source. A no-evidence reply is saved with a UUID, language, outcome, creation time, and its own expiry. Source-backed questions retain their image relationship and inherit its expiry. History and playback enforce permission and retention. Revocation deletes both kinds, and the worker cleans up expired questions even in sessions with no images.

The browser lists up to 50 unexpired questions, labels missing evidence, and offers replay for each entry. Replay asks the server for current authorization; late responses are ignored after a session change or Stop voice. Unchanged polling keeps the existing history DOM, avoiding unnecessary loss of focus.

## Checks performed

| Check | Result |
|---|---|
| New history API regressions | **8 passed**: English/French, application restart, speech text, independent expiry, session isolation, revocation race, mixed history, stopped session and invalid requests |
| New SQLite migration regressions | **5 passed**: preserved old answers, repeat migration, image deletion cascade, rollback after table drop, legacy expiry, orphan detection, actionable startup error |
| Full backend suite (`python -m pytest -q`) | **119 passed, 1 failed**; failure described below |
| Browser-controller tests (`node --test tests/web_question_history.test.cjs`) | **7 passed** with DOM and speech stubs: refreshed history, language, empty state, retention rejection, revocation, pending-response cancellation and stable history nodes |
| Backend lint (`python -m ruff check .`) | **Passed** |
| JavaScript syntax (`node --check backend/web/app.js`) | **Passed** |
| Database initialization CLI on a temporary SQLite database | **Passed twice**, including repeat initialization |
| Contract export (`python scripts/export_contracts.py`) | **Passed**; API version is 0.4.1 |

The full-suite failure is `test_real_webrtc_sends_only_processed_video_and_stops_on_revoke`. It fails while `ifaddr` calls `getifaddrs`, before establishing the connection: `PermissionError: [Errno 1] Operation not permitted`. This runtime cannot enumerate the network interfaces needed for that test. The test was not removed or weakened; real WebRTC remains a Windows/phone acceptance check. This is not an all-green full-suite result.

Test environment: Linux, Python 3.12.14, temporary SQLite database, synthetic demo inference and explicit privacy stubs for API tests. Test dependencies were installed from the supplied `requirements-dev.txt`; dependency requirements were not changed. The run reported deprecation warnings from Starlette/httpx and SQLite datetime adaptation.

## Migration behavior

Run `backend/scripts/init_db.py` with the server stopped and a database backup available. The SQLite upgrade creates and fills a replacement question table inside an explicit transaction, verifies row counts and foreign keys, preserves indexes, then replaces the original. A simulated failure after the original table is dropped verifies rollback restores it. Old language values remain unknown (`null`), because v0.4 did not store them. A legacy source without an expiry does not acquire a new retention period.

MySQL uses retryable ALTER/backfill steps because its DDL does not have SQLite's rollback behavior. This path is implemented but **not integration-tested against a live MySQL server** here. Check it on a disposable restored database before use. Standard SQLite v0.4 is the tested migration target; custom triggers, constraints, or incoming question-table foreign keys require manual review instead of silent removal.

## Limits and remaining work

- No Windows or Samsung device was available. Actual voice output, refresh behavior in those browsers, HTTPS trust, camera and WebRTC still need the included manual checks.
- JavaScript tests exercise controller behavior with stubs, not a rendered browser. No new browser screenshots or visual QA pass are claimed.
- Flutter source was not changed, built or retested. No APK is supplied. A native question-history screen is not added by this patch.
- Real local/cloud model inference was not rerun; this change targets storage and retrieval of replies, not model answer quality or speed.
- F01/F02/F04, the full design overhaul, and full Arabic UI/model support remain separate work. Older documents and images in this ZIP are historical evidence, not new v0.4.1 results.

Follow `UPGRADE_V041_WINDOWS.md` for installation and device acceptance.
