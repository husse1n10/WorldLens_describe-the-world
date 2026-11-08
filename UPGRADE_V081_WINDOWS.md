# Apply the v0.8.1 patch to an existing Windows installation

Stop the backend with **Ctrl+C in its PowerShell window** before changing source files. Keep the browser open for the follow-up test.

Open PowerShell in the existing `backend` directory (the one containing `app`, `web`, `models-cache` and `.venv`). Use the **full tested commit SHA supplied with the patch** in place of `TESTED_COMMIT_SHA`:

```powershell
$revision = "TESTED_COMMIT_SHA"
Invoke-WebRequest -UseBasicParsing -Uri "https://raw.githubusercontent.com/husse1n10/WorldLens_describe-the-world/$revision/backend/scripts/apply_update.py" -OutFile ".\scripts\apply_update.py"
.\.venv\Scripts\python .\scripts\apply_update.py --revision $revision
```

Continue only if the updater reports `Updated 9 runtime files to v0.8.1`. It downloads and checks all file hashes and Python syntax before replacing source. Previous source files are backed up under `backend/upgrade-backups/`. Settings, models and media paths are excluded from its fixed update list. A network, checksum or syntax failure stops before source replacement; an application-stage write failure attempts rollback and reports the backup location.

Start the localhost server again:

```powershell
.\.venv\Scripts\python scripts/run.py
```

Refresh the app and check for **v0.8.1 · Image upload** in Settings or the footer. The access token may need to be entered again after refreshing; it is not stored by the browser. Reuse the existing local models; no new model downloads or dependencies are needed for this patch.

For phone/LAN testing, use the existing trusted-certificate setup and your usual `--lan` command instead. This patch does not complete phone/camera acceptance automatically.
