# Upgrade to v0.8.0 on Windows

This release adds optional, experimental **printed Arabic camera text → English/French meaning**. Choose English or French as before. Arabic UI, conversation, microphone language and speech are outside this change. The redesign and v0.7 reliability fixes are included.

Clear words and signs are the first scope. Tests exposed dropped digits and unstable readings: Arabic-containing lines with digits are withheld, and disagreeing OCR passes are rejected. Mixed Arabic/English on one line, handwriting, stylized fonts and real phone-camera accuracy are not validated. See [the measured results and limits](docs/V080_ARABIC_TEXT.md).

## Install into your existing project

1. Stop capture, press **Ctrl+C** in the server window, and wait for shutdown.
2. Keep your previous release. Back up custom code and the stopped database. If SQLite WAL/SHM sidecars exist, use SQLite's backup facility; the main database file alone may be incomplete.
3. Extract `AI_Describes_World_v0.8.0.zip` separately. Copy `backend/app`, `backend/web`, `backend/scripts`, `backend/tests`, `contracts`, and the root `scripts` directory into your existing project, replacing matching source files after comparing custom edits. Also copy **`backend/model-revisions.json` and `backend/requirements-arabic.txt`**. Keep the new README, this guide, `docs/PROJECT_STATUS.md`, and `docs/V080_*` with `docs/audit/v080`.
4. Preserve your existing `backend/.env`, `.venv`, `models-cache`, certificates, media and database. Keep your token and trusted HTTPS setup. Database schema 4 is unchanged; no Arabic database migration is needed.
5. From your existing `backend` directory, with the existing local AI dependencies installed, run:

```powershell
.venv\Scripts\python -m pip install -r requirements-arabic.txt
.venv\Scripts\python -m pip check
.venv\Scripts\python scripts/download_models.py --only arabic-ocr ar-en
```

The optional dependencies pin RapidOCR 3.10.0, python-bidi 0.6.7 and ONNX Runtime 1.31.1. Keep your existing `OCR_ENGINE` choice; Arabic uses a separate recognizer. The added model folders are approximately 310 MiB, excluding dependencies and downloader caches. Downloading pretrained weights is not training. Internet is needed for installation/download; inference loads the files locally. The default download command excludes the optional Arabic models. With a custom `MODEL_CACHE`, pass the same path with `--cache`.

For a fresh installation, follow [SETUP_WINDOWS.md](SETUP_WINDOWS.md) first, including `requirements-ai.txt` and the normal model download, then perform the optional steps above. French output also needs the existing `en-fr` model from that normal download. Do not recreate an existing working virtual environment just for this upgrade.

6. Add or update this setting once in your existing `backend/.env`:

```text
ARABIC_TEXT_ENABLED=true
```

Use your normal local configuration (`AI_MODE=local`) for the first trial. Optional cloud deployment has not been evaluated for this release.

7. Start the server:

```powershell
.venv\Scripts\python scripts/init_db.py
.venv\Scripts\python scripts/run.py --lan
```

Phone camera access still needs trusted HTTPS. For laptop-only HTTP testing, omit `--lan`. Hard-refresh `/dashboard` with **Ctrl+F5** and reload `/app` on the phone. Confirm **v0.8.0** in Settings or the footer. Update backend and browser together. A true `arabic_text_enabled` status indicates configuration, not successful model loading or verified accuracy.

## Try the feature

1. Choose **English** or **French**, open **Read text**, and point the camera at a clear printed Arabic word or sign. Wait for the retained frame's analysis; this is sampled-frame reading, not continuous word tracking.
2. Start with `صيدلية` (pharmacy), `ممنوع الدخول` (no entry), or `مخرج الطوارئ` (emergency exit). Output labels its meaning as a translation from Arabic that may contain errors. A translation can be awkward even when the Arabic was recognized correctly.
3. Select that frame in Memory and ask **“What does this sign mean?”** or **“Que signifie ce panneau ?”**. Verify its capture time. The phone's existing English/French voice reads the answer.
4. Search recent memory with a translated word such as **“pharmacy”** or **“pharmacie”**. Translations can help retrieve the frame; ambiguous matches still require selecting a frame. This is a lexical aid, not a search-accuracy guarantee.
5. Try Arabic with digits and then blurred print. Numeric lines should report unreliable numbers. Rejected or missing text should produce uncertainty. A high OCR score does not prove a reading is correct.

Raw accepted Arabic OCR remains in the protected result alongside translation metadata. Display and speech use English/French. The fields expire/delete with the frame; no separate image store is added. Existing frames are not automatically retranslated or reindexed. Capture a new frame, or ask to read an unexpired old frame; the latter reruns incompatible OCR without rewriting the original analysis.

## Device acceptance

Windows 11/Python 3.13 and Samsung Chrome still need a real run. Have an Arabic reader check spelling and meaning across fonts, angles, lighting, distances, glare, longer signs, mixed scripts, numbers and blank scenes. Record wrong readings and abstentions separately. Repeat English/French text, microphone and speech; streaming/reconnects; expiry and Stop & delete; and a longer session recording RAM and latency. Keep the original F01–F04 checks from [UPGRADE_V070_WINDOWS.md](UPGRADE_V070_WINDOWS.md). See [V080_TEST_RESULTS.md](docs/V080_TEST_RESULTS.md).

## Disable or roll back

Set `ARABIC_TEXT_ENABLED=false` and restart to stop optional Arabic OCR. Existing English/French processing remains available. Already-stored translations remain until normal expiry or Stop & delete.

To roll back, stop the server and restore your v0.7.0 source backup, including its model manifest. Database schema 4 is unchanged. Rollback cannot recover expired/deleted memory. Optional model files can remain unused; the new dependency versions are not claimed to be tested with the old release. Keep backups private.
