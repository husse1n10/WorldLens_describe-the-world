# Upgrade to v0.7.0 on Windows

This release includes the redesign, expiry fixes, and earlier answer safeguards. It adds interactive priority, verified OCR reuse, clearer memory matching and frame choices, model activity messages, and stage timing reports. No new model downloads, dependencies, database schema, or Flutter build are required.

## Install

1. Stop capture, press **Ctrl+C** in the server window, and wait for shutdown.
2. Keep your previous release. Back up custom source changes and the stopped database. If SQLite WAL/SHM sidecars exist, use SQLite's backup facility; copying only the main database file is not a complete backup.
3. Extract `AI_Describes_World_v0.7.0.zip` separately. Copy `backend/app`, `backend/web`, `backend/scripts`, `backend/tests`, `contracts`, and the root `scripts` folder into your existing project, replacing matching source files after comparing custom edits. Keep this guide, the new README, `docs/PROJECT_STATUS.md`, and `docs/V070_*`.
4. Keep your existing `backend/.env`, `.venv`, `models-cache`, certificates, media, and database. Reuse your token and trusted HTTPS setup.
5. From the existing `backend` folder, run:

```powershell
.venv\Scripts\python scripts/init_db.py
.venv\Scripts\python scripts/run.py --lan
```

Database schema 4 is unchanged. Initialization still handles older supported databases; if it fails, retain the database and error text. Laptop-only HTTP testing can omit `--lan`. Phone camera access still needs trusted HTTPS.

6. Hard-refresh `/dashboard` on the laptop with **Ctrl+F5** and reload `/app` on the phone. Check **v0.7.0** in Settings or the footer. Update backend and browser together.

## Acceptance before Arabic

Use a controlled, consented scene and your normal local AI configuration.

- **Memory choice:** capture two different cups or signs. Ask a broad recent-memory question. When scores are close, the app should offer possible frames. Select one and ask again; the answer should show that frame's capture time. A clear match may answer directly; not every broad query triggers a choice.
- **Selection stability:** select a frame, then collect more than 12 newer frames while the selected frame remains unexpired. It should remain selected and clear at expiry, session change, deletion, or a source-unavailable response.
- **Repeated reading:** ask to read the same completed frame several times. Eligible stored OCR should be reused; the timing summary can show a nonzero verified reuse count. Unsupported or old OCR metadata deliberately falls back to fresh OCR.
- **Responsiveness:** ask or record while background analysis runs. The active model call finishes first; the interactive request should precede the next queued background model call. First-load messages should explain delays. This is not a latency guarantee.
- **Core device run:** check phone-to-laptop video, English/French typing and microphone transcription, answer speech, reconnect, returning from a backgrounded phone tab, and a 30-minute session. Record errors and peak process RAM.
- **Privacy and retention:** repeat expiry and Stop & delete checks, including an offline phone and physical deletion from `backend/media`. See `UPGRADE_V060_WINDOWS.md`. A disconnected client learns remote revocation after reconnection; local expiry still applies.
- **Original cases:** repeat banknote/sign/unclear-print cases (F01), the original French bottle prompts and wording constraints (F02), history/replay/expiry (F03), and clear/occluded/absent Find targets (F04). Record wrong answers and abstentions separately. Code guards do not establish camera accuracy.

These device and real-model checks remain open. Arabic is the next language milestone after this acceptance and has not been enabled here.

## Collect timings

From `backend`, after your test session:

```powershell
.venv\Scripts\python scripts/summarize_performance.py --log-dir logs | Out-File -Encoding utf8 performance-summary.json
```

Use your configured audit directory if different. Record CPU, RAM, Python version, AI mode, model revisions, and whether the server was freshly started. The report contains aggregate durations and counts without prompts, image contents, OCR, answers, tokens, or request IDs. See `docs/V070_PERFORMANCE_AND_RETRIEVAL.md` for interpretation.

## Rollback

Stop the server and restore your v0.6.0 source backup. The database schema is unchanged. Rollback cannot restore expired or deleted memory. A rollback before v0.4.1 also needs the matching older database backup. Keep backups private.
