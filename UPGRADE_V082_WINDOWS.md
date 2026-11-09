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

### Refresh an existing temporary checkout

The current v0.8.2 installer includes the 9 November price-answer correction. Use your existing temporary checkout and stop the backend before applying it. Git fetches the update and copies just the installer into the temporary working tree. The installer verifies the runtime bytes inside the archive, which also handles a checksum mismatch in the loose source checkout.

Set `$worldLensUpdate` to the temporary path printed by the earlier `git clone` and run the commands from your installed backend folder. The correction reuses the current model cache.

```powershell
git -C $worldLensUpdate fetch origin fix/worldlens-reading-0.8.1
if ($LASTEXITCODE -ne 0) { throw 'GitHub fetch failed.' }
git -C $worldLensUpdate checkout FETCH_HEAD -- updates/WorldLens_v0.8.2_patch.zip
if ($LASTEXITCODE -ne 0) { throw 'Could not retrieve the installer.' }
$patch = Join-Path $worldLensUpdate 'updates\WorldLens_v0.8.2_patch.zip'
if ((Get-FileHash -LiteralPath $patch -Algorithm SHA256).Hash -ne '8f6ef89da02ec6aa3da1724aac6e3a9a3981b11f288c0a751b81dd70248905f1') { throw 'Installer checksum mismatch.' }
.\.venv\Scripts\python $patch --backend .
if ($LASTEXITCODE -ne 0) { throw 'Runtime update failed. The backend was not restarted.' }
.\.venv\Scripts\python scripts/run.py
```

Refresh the page, reconnect and upload the price card. Ask “What is the price on this card?” to verify the explanation when the digits are uncertain.

## Offline update with the object model included

The offline bundle contains the original v0.8.2 build. Apply the Git checkout update above for the price-answer correction.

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
