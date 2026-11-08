# Upgrade to v0.6.0 on Windows

v0.6.0 includes the v0.5.0 redesign and earlier fixes. It adds independent memory cleanup, browser expiry during connection failures, visible expiry times, and a timing-summary command. It needs no new AI models, dependencies, database schema, or Flutter build.

## Install

1. Stop your camera session. Press **Ctrl+C** in the server window and wait for shutdown.
2. Keep your previous ZIP, back up custom source changes, and back up your database while the server is stopped. Use SQLite's backup facility if WAL/SHM sidecars exist; copying just the main database file in that case is not a complete backup.
3. Extract `AI_Describes_World_v0.6.0.zip` separately. Copy `backend/app`, `backend/web`, `backend/scripts`, `backend/tests`, and `contracts` from `ai_describes_world_v0.6.0` into your existing project, replacing matching source files after comparing any custom edits. Keep this guide, the README, and `docs/V060_*`.
4. Keep your existing `backend/.env`, `.venv`, `models-cache`, `certs`, `media`, and database. Reuse your current token and certificates.
5. From your existing `backend` folder, run:

```powershell
.venv\Scripts\python scripts/init_db.py
.venv\Scripts\python scripts/run.py --lan
```

Initialization is unchanged since the v0.4.1 history migration. If it fails, keep the database and error text; do not delete your database. Live MySQL validation remains outstanding. Laptop-only HTTP testing can omit `--lan`; phone camera access still requires your trusted HTTPS setup.

6. Hard-refresh `/dashboard` on the laptop with **Ctrl+F5** and reload `/app` on the phone. Check for **v0.6.0** in Settings or the footer. Both the backend and browser source must be updated together: this browser requires the new expiry metadata.

## Check the fixes on Windows and Samsung

- Run a consented test session, stop the stream, then inspect Memory. Frames and past questions should show **Expires** times in your device's local time.
- Select a retained frame and ask a question. At that frame's expiry, its thumbnail, source selection, answer, history entry and any related speech should clear. An answer without an image has its own expiry.
- To test a connection failure, keep the stopped session's memory page open and disconnect the phone from the laptop's Wi-Fi. Leave the page visible until its displayed expiry time: memory should clear even though polling reports a connection error. Reconnect afterward. Use a controlled scene with consenting people.
- Switch away from the page and return after expiry. Old memory must not reappear. Mobile browsers may suspend timers while hidden; the app rechecks on return. Navigating away clears this tab's cached memory and stops local media.
- Stop & delete a test session; verify the other connected device clears it when it receives the revocation. A disconnected device cannot learn a remote revocation until reconnection; its local expiry still applies.
- Check `backend/media` after expiry while the server remains running. Normal cleanup checks every 60 seconds after the previous sweep; file locks, database failures and backlogs can delay physical deletion. Expired data is denied by the API before that deletion completes. Locked files retain a durable retry entry.
- Repeat a normal phone/laptop camera session, English and French questions, microphone recording, and Stop & delete. The local models and their earlier answer safeguards are unchanged.

For a shorter controlled test, you can temporarily set `CAPTURE_RETENTION_MINUTES=1` in `backend/.env`, restart, and create a **new** test session. Restore your original setting and restart afterward. Changing the setting does not rewrite existing frame deadlines.

## Measure your laptop workload

After running your own test session, from `backend`:

```powershell
.venv\Scripts\python scripts/summarize_performance.py --log-dir logs
```

To save the summary locally:

```powershell
.venv\Scripts\python scripts/summarize_performance.py --log-dir logs | Out-File -Encoding utf8 performance-summary.json
```

If you configured another `AUDIT_DIR`, use that directory. The command reads existing rotated logs and exports aggregate counts, median, p95 and maximum duration; it omits request identifiers, tokens, prompts, OCR, answers and images. It does not run a benchmark. Old events without durations are excluded. Record your CPU, RAM, model revisions, AI mode and whether models were already loaded alongside any comparison; mixed cold/warm or mixed-mode logs are not a controlled speed comparison.

## Rollback

Stop the server, then restore your v0.5.0 source backup. v0.6.0 uses the same database schema. Source rollback cannot restore memory that has already expired or been deleted. If going back to v0.4 itself, also restore the matching pre-v0.4.1 database backup. Keep backups private.
