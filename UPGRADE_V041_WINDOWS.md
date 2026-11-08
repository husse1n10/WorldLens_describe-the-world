# Upgrade v0.4 to v0.4.1 on Windows

This patch fixes **F03: a question with no matching image disappeared from Past questions**. It also adds a Read answer aloud button to each history entry. It does not yet implement the full visual redesign or full Arabic support.

## 1. Stop and back up

1. Stop capture on the phone. In the server's PowerShell window press **Ctrl+C** and wait for shutdown.
2. Keep your original v0.4 ZIP. If you edited source files locally, also copy `backend/app`, `backend/web`, and `backend/scripts` somewhere safe before replacing them.
3. Back up your database **while the server is stopped**. With the default `DATABASE_URL=sqlite:///world.db`, copy `backend/world.db` to a private backup location. If SQLite `-wal` or `-shm` files remain, use SQLite's backup facility instead of copying only the main file. If your database URL points somewhere else, back up that database instead.

The database is not included in this release ZIP. Keep the backup on your own computer; it contains retained session data. Delete it after confirming the upgrade if you no longer need rollback.

## 2. Copy the updated source into your existing installation

Extract the new ZIP to a separate folder. Inside it you will find `ai_describes_world_v0.4.1`.

Copy these folders from that new folder to the **same locations in your existing project**, allowing matching source files to be replaced:

| Copy from the new project | Destination in the existing project |
|---|---|
| `backend/app` | `backend/app` |
| `backend/web` | `backend/web` |
| `backend/scripts` | `backend/scripts` |
| `backend/tests` | `backend/tests` |
| `contracts` | `contracts` |

Also copy `UPGRADE_V041_WINDOWS.md` and `docs/V041_TEST_RESULTS.md` if you want these instructions beside your installed project. Keep the new ZIP as the complete v0.4.1 source/evidence package.

Your existing `backend/.env`, `.venv`, `models-cache`, `certs`, `media`, and database stay in their current locations. Do not replace these with new empty folders. You do not need to rerun environment setup, model downloads, certificate creation, or dependency installation for this patch.

If you have customized the source folders above, compare your changes before replacing them; the release assumes the supplied v0.4 source.

## 3. Migrate and restart

Open PowerShell in your **existing project's backend folder**, where `.env` and `.venv` already exist:

```powershell
.venv\Scripts\python scripts/init_db.py
```

Wait for `sqlite v0.4.1 tables are ready. Existing rows were preserved.` If migration fails, keep the server stopped and save the error text. Do not delete the database or rerun setup to work around it. A SQLite migration interrupted during the question-table rebuild rolls that table back; rerunning after the underlying problem is resolved is supported.

Then use your existing launch command:

```powershell
.venv\Scripts\python scripts/run.py --lan
```

For laptop-only HTTP testing, omit `--lan`. Keep the same server address and token. Hard-refresh the laptop dashboard with **Ctrl+F5** so it loads the updated JavaScript. Reload the phone page as well. The laptop header shows **v0.4.1**; it is hidden on narrow phone layouts.

MySQL users: the migration includes a resumable MySQL path, but it has not been executed against a MySQL server in this update's validation. Test it on a restored disposable copy first. SQLite is the verified upgrade route for this patch.

## 4. Check F03 on Windows and your Samsung phone

Complete these checks within the configured retention period (15 minutes by default):

1. Start a consented session on the phone. Open it from the laptop dashboard.
2. Leave **Search recent session memory** selected. Ask about an object that is not in the stored frames. When the reply says it cannot find a relevant recent image, confirm the question and reply also appear under **Past questions** with **No matching image**. No fake image should appear.
3. Press **Read answer aloud** on that history entry. Repeat in French and check the installed French voice. The saved language is used even if you later change the language selector.
4. Stop the stream. Refresh the dashboard and reconnect with your token. Refresh the session list and choose the **same session**, then press **Open selected session**. The question should still be there. Starting a new session gives you a different history.
5. Select a retained frame and ask a question. Both the sourced answer and the earlier no-evidence answer should appear in history, each once for that request.
6. Use **Someone said no / delete** for the session. All its question entries should disappear and become unavailable for playback. A different session's history should be unaffected.

Tokens and the selected session are intentionally not stored in browser storage; refreshing requires reconnecting. Questions already lost by v0.4 cannot be recovered by this patch. A second submitted question is a new record; request deduplication is not part of this update.

For an expiry check, use a separate test session with a short retention setting. An answer disappears after its expiry, and the server refuses to replay it. Physical database cleanup runs periodically while the worker is active and may be delayed by a long inference. Stopping capture alone keeps unexpired history; revoking permission deletes it.

## If rollback is needed

Stop the server. Restore the old source folders and the matching pre-upgrade database backup together. Do not run old code against the upgraded question table. Keep the failed upgrade copy for diagnosis; never share `.env`, database files, private keys, or real captures as an error report.

## What to report back

Send the failing step number, whether it was on laptop or phone, the visible error text, and whether the history survived reopening the same session. The most useful next result is: **no-evidence reply → saved history → refresh → speech replay → delete**.
