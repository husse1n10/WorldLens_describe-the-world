# Update an existing Windows installation to v0.8.2

Keep your current environment, app token, certificates, database, captures and downloaded models. Stop the backend with **Ctrl+C in its PowerShell window** before installing.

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
