# Apply the v0.8.1 patch to an existing Windows installation

The repository is private. Anonymous PowerShell downloads from raw.githubusercontent.com return 404 even when the file exists. Use the small self-contained patch while signed in to GitHub; it needs no network requests or tokens when run.

1. Stop the backend with **Ctrl+C in its PowerShell window**.
2. Open [the patch ZIP](updates/WorldLens_v0.8.1_patch.zip) while signed in to GitHub and choose **Download raw file**. Save it in Downloads. This ZIP is executable by Python; do not extract it.
3. Open PowerShell in your existing `backend` directory (containing `app`, `web`, `models-cache` and `.venv`) and run:

```powershell
.\.venv\Scripts\python "$env:USERPROFILE\Downloads\WorldLens_v0.8.1_patch.zip" --backend .
```

Use the actual saved filename if the browser added a suffix such as `(1)`. Continue only if the patch reports `Updated 9 runtime files to v0.8.1`. It checks all file hashes and Python syntax before replacing source. Previous source files are backed up under `backend/upgrade-backups/`. Settings, models and media paths are excluded from the fixed update list. A validation failure stops before source replacement; a write failure attempts rollback and reports the backup location.

4. Start the localhost server again:

```powershell
.\.venv\Scripts\python scripts/run.py
```

Refresh the app and check for **v0.8.1 · Image upload** in Settings or the footer. Reconnect with your existing app token if asked. Reuse the installed local models; no new model downloads or dependencies are needed for this patch.

For phone/LAN testing, keep using the existing trusted-certificate setup and your usual `--lan` command instead. This patch does not complete phone/camera acceptance automatically.

## Alternative local archive installation

The updater also accepts a complete repository ZIP downloaded while signed in. After extracting that repository ZIP, run its `backend/scripts/apply_update.py` with your existing Python, `--archive PATH_TO_REPO_ZIP`, and `--backend PATH_TO_EXISTING_BACKEND`. It reads only the fixed patch members without extracting arbitrary archive paths. The old `--revision` download mode requires publicly accessible files and is not the installation method for this private repository.
