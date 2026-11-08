# Update an existing Windows installation to v0.8.2

Keep your current environment, app token, certificates, database, captures and downloaded models. Stop the backend with **Ctrl+C in its PowerShell window** before installing.

## Direct GitHub update, without a manual ZIP download

This also works when the existing app was extracted from a ZIP and has no Git history. It requires the `git` command and access to the private repository. Sign into GitHub if Git prompts you. The current update is on `fix/worldlens-reading-0.8.1`; `main` does not yet contain it.

The commands create a separate temporary source checkout and run its included self-contained installer. The installer reads the original runtime bytes from inside the small checked-in patch, independently of Git's source checkout format, and validates the file hashes and Python syntax before replacement. It keeps source backups and preserves `.env`, the database, captures, certificates and other cached models. The object detector is fetched automatically only if its pinned weights are missing or invalid. No Python packages are reinstalled.

```powershell
cd "C:\Users\Hussein\Downloads\WorldLens_describe-the-world-main\WorldLens_describe-the-world-main\backend"
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'Git is not installed. No files were changed.' }
$worldLensUpdate = Join-Path $env:TEMP ("WorldLens-update-" + [guid]::NewGuid().ToString('N'))
git clone --config core.autocrlf=false --depth 1 --branch fix/worldlens-reading-0.8.1 https://github.com/husse1n10/WorldLens_describe-the-world.git $worldLensUpdate
if ($LASTEXITCODE -ne 0) { throw 'GitHub checkout failed. No update was applied.' }
.\.venv\Scripts\python "$worldLensUpdate\updates\WorldLens_v0.8.2_patch.zip" --backend .
if ($LASTEXITCODE -ne 0) { throw 'Runtime update failed. The backend was not restarted.' }
.\.venv\Scripts\python scripts/download_models.py --only objects
if ($LASTEXITCODE -ne 0) { throw 'Object model setup failed. The backend was not restarted.' }
.\.venv\Scripts\python scripts/run.py
```

Refresh the browser and check for **v0.8.2 · Visual evidence** and object detection available in Settings. These commands do not turn the existing ZIP folder into a Git checkout, so do not run `git pull` there. Keep using the separate source checkout for future updates. The clone contains the evaluation tooling too; its documentation is under `docs/EVALUATION_WORKFLOW.md`.

### Recover a checkout that reports a checksum mismatch

Git checkout conversion or attributes can change the source bytes. The source-mode installer correctly refuses a checksum mismatch. `.gitattributes` and `core.autocrlf=false` cover the normal checkout case, but a higher-priority attribute can still force another format; the exact cause on a particular PC needs its hashes/configuration to establish.

For an already downloaded temporary checkout from the commands above, keep the same PowerShell window and `$worldLensUpdate` value. Use the small self-contained patch already included in that checkout. Do not download another ZIP, reclone, edit expected hashes or disable verification. The SHA-256 check below verifies the tested 86,710-byte patch before executing it. The installer then verifies its own embedded runtime files. Only the object-model setup can require a download, if that weight is not already valid in the cache.

```powershell
$patch = Join-Path $worldLensUpdate 'updates\WorldLens_v0.8.2_patch.zip'
if (-not (Test-Path -LiteralPath $patch -PathType Leaf)) { throw 'The included patch was not found. No update applied.' }
if ((Get-FileHash -LiteralPath $patch -Algorithm SHA256).Hash -ne 'ae8b44171e11e3ab681d78170685fba456a5d85ca7c872bab61276204c219983') { throw 'Patch checksum mismatch. No update applied.' }
.\.venv\Scripts\python $patch --backend .
if ($LASTEXITCODE -ne 0) { throw 'Runtime update failed. The backend was not restarted.' }
.\.venv\Scripts\python scripts/download_models.py --only objects
if ($LASTEXITCODE -ne 0) { throw 'Object model setup failed. The backend was not restarted.' }
.\.venv\Scripts\python scripts/run.py
```

If the window was closed, set `$worldLensUpdate` to the exact temporary checkout path printed by the earlier `git clone`. Do not use the installed project folder as that path. Checksum verification remains enabled throughout.

## Offline update with the object model included

Save `WorldLens_v0.8.2_offline.zip` to Downloads. This is a Python-executable ZIP; **do not extract it**. The installer checks the complete source and the pinned YOLOX model before replacement, keeps source backups under `upgrade-backups/`, and attempts rollback if a write fails. It adds the one object model and leaves the existing OCR, translation, vision, CLIP and Whisper weights alone. The Apache model license is included.

For the existing installation used in this chat:

```powershell
cd "C:\Users\Hussein\Downloads\WorldLens_describe-the-world-main\WorldLens_describe-the-world-main\backend"
.\.venv\Scripts\python "$env:USERPROFILE\Downloads\WorldLens_v0.8.2_offline.zip" --backend .
if ($LASTEXITCODE -eq 0) { .\.venv\Scripts\python scripts/run.py }
```

Use the actual saved filename if the browser added a suffix. The patch reports **Updated 23 runtime files to v0.8.2**. It makes no network requests and does not change `.env`. Refresh the browser and check **v0.8.2 · Visual evidence** in Settings/footer. Settings should show object detection available and image enhancement on. Reconnect with the existing token if asked.

## Small source-only patch

The repository's [WorldLens_v0.8.2_patch.zip](updates/WorldLens_v0.8.2_patch.zip) is the smaller code-only update. Download it while signed into the private GitHub repository. After applying it with the same `--backend .` command, download the new object model before restarting:

```powershell
.\.venv\Scripts\python scripts/download_models.py --only objects
.\.venv\Scripts\python scripts/run.py
```

No new Python dependency is needed. The model download is checked against its pinned SHA-256 before replacing any cached file. Fresh installations can keep using the normal setup/model-download commands; the default model set now includes this detector.

## Acceptance

Keep the camera off for the first tests: repeat the five known images, source questions and unrelated timetable question. Then use consented photos of clear common objects to check stored labels, boxes and positions. The class vocabulary does not include generic doors/signs. Text-location feedback is cautious and is not a physical sign detection.

Phone/voice/accessibility and sustained-performance tests are still required. For phone/LAN use, retain the existing trusted HTTPS configuration and your usual `--lan` launch command. See [v0.8.2 behavior and evidence](docs/V082_VISUAL_EVIDENCE.md).
