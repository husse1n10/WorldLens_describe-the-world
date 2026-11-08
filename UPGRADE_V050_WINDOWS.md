# Upgrade to v0.5.0 on Windows

v0.5.0 brings the browser redesign to your existing app. It includes every v0.4.1 and v0.4.2 fix. It does not require new AI models, Python packages, a new database, or a Flutter rebuild.

## Install

1. Stop the camera session, then press **Ctrl+C** in the laptop server window. Wait for shutdown.
2. Keep your previous release ZIP and back up locally modified source. Back up your database while the server is stopped. For SQLite, use its backup facility if WAL/SHM sidecars are present; do not copy only the main file in that case.
3. Extract `AI_Describes_World_v0.5.0.zip` separately. From `ai_describes_world_v0.5.0`, copy `backend/app`, `backend/web`, `backend/scripts`, `backend/tests`, and `contracts` into your existing project, replacing matching source files. Keep this guide, the new README, and `docs/V050_*` for reference. Compare any custom source changes first.
4. Keep your existing `backend/.env`, `.venv`, `models-cache`, `certs`, `media`, and database. Do not replace them or download models again.
5. From your existing `backend` folder, run:

```powershell
.venv\Scripts\python scripts/init_db.py
.venv\Scripts\python scripts/run.py --lan
```

There is no database migration beyond the v0.4.1 history upgrade. Running initialization again is safe and covers upgrades from v0.4. If it fails, keep the database and the error text; do not delete the database. Live MySQL migration remains separately unverified.

6. Open your existing HTTPS phone address ending in `/app`. Open `/dashboard` on the laptop. Hard-refresh the laptop with **Ctrl+F5** and reload the phone page. Look for **v0.5.0** in Settings or the footer, then connect with the same access token.

For laptop-only HTTP testing, omit `--lan`. Phone camera access still requires a trusted HTTPS certificate. Continue using your existing certificate setup.

## Where the controls moved

| Task | New location |
|---|---|
| Connect to the laptop | Connection setup at the top; collapses after connection |
| Start a camera or open a phone session | Live |
| Change Describe / Read / Find or answer language | Live; stop the stream before changing options |
| Ask about recent memory | Live → Ask your assistant |
| Ask about one retained frame | Memory → Frames → Ask about this frame |
| Replay an earlier answer | Memory → Past questions |
| Change phone/dashboard role | Settings → This device |
| Disable automatic answer speech | Settings → Voice & reading |
| Increase text size | Settings → Larger text |
| Stop or revoke and delete | Session bar at the top of every screen |

Preferences last for the current tab. Access tokens and frames are not stored in browser storage. Stop stream keeps consented memory until it expires; Stop & delete also revokes permission and deletes stored session content. If deletion is not confirmed, keep the tab open and retry. The app blocks replacement sessions until the deletion retry succeeds.

## Check on your Windows laptop and Samsung phone

- Start only after everyone agrees. Cancel once and verify the phone camera never starts.
- Start a new session; verify the laptop receives covered video and that face protection still works in a controlled, consented scene.
- Open each navigation screen during streaming. Stop and delete must remain reachable from each screen. Switching an in-app screen should not stop the stream; switching away from the browser should.
- Use Describe, Read, and Find. Stop before changing mode/language, then restart. Check English and French questions.
- Select a memory frame. Live should open with the selected timestamp and the question field focused. Use recent memory instead should clear that source.
- Record a question, stop early, and review its transcript. Also let a recording reach 15 seconds. Check that the microphone indicator turns off.
- Disable automatic speech; ask a question; confirm it stays silent until Read answer aloud is selected. Test Stop voice.
- Open Memory → Past questions; reopen the same stopped session and replay a French answer. No-matching-image answers must also remain visible until expiry.
- Test larger text, browser zoom, keyboard Tab/Enter/Escape, and your actual screen reader. Check that the on-screen phone keyboard does not cover important controls.
- Stop & delete a test session. Verify its frames/questions disappear from both devices. Repeat the original F01–F04 camera cases from `UPGRADE_V042_WINDOWS.md`; visual polish does not establish model accuracy.

## Rollback

Stop the server and restore your v0.4.2 source backup. v0.5.0 does not change its database schema. If rolling back to v0.4 itself, restore the matching pre-v0.4.1 database backup too. Keep backups private.
