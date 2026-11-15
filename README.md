> v0.8.2: see [object evidence, image enhancement and validation](docs/V082_VISUAL_EVIDENCE.md) and [Windows update](#local-windows-setup). Source/components are tested; final Windows/phone acceptance remains open. The earlier [v0.8.1 Windows baseline](docs/V081_WINDOWS_BASELINE.md) is retained as development evidence.

# WorldLens — v0.8.2

## Azure classroom demo

Open [WorldLens on your phone](https://worldlens-demo.francecentral.cloudapp.azure.com/app) and the [dashboard on your laptop](https://worldlens-demo.francecentral.cloudapp.azure.com/dashboard). Sign in with the same WorldLens account on both devices to view your own session.

1. On the phone, choose **English** or **Français**, then select **Start with permission**. Once the camera is live, point it at a clear sign until a frame appears in **Memory**.
2. On the laptop, open **Phone session** from Home. Select **Refresh sessions**, choose the active **Live** session, and select **Open selected session** to see the protected stream.
3. Turn the phone camera away from the sign. Select **Record question**, ask what the sign said, review the transcript, and select **Ask assistant**. Use **Memory → Past questions → Read answer aloud** to replay the answer.
4. On the laptop, open **Memory → Answers** and select the question. Its detail pane shows the answer, the protected source photo and its capture time when available.

The laptop outlines saved OCR regions that match the answer and lists the corresponding text below the photo. The boxes follow the saved OCR line boundaries.

Local OCR can straighten a tilted sign when its boundary is visible. If the corrected reading is accepted, **Memory → Photos** and **Memory → Answers** show the straightened crop beside the protected original. OCR boxes are mapped to the original photo.

To compare a printed notice, analyze a clear photo in **Read its text**, open **Ask about photo**, and use **Compare a notice → Remember photo** with a name. Take and analyze a newer photo in the same session and use **Compare with remembered photo**. The voice commands “Remember this notice as the lab schedule” and “What changed on the lab schedule?” do the same. On the laptop, open that session and use **Memory → Notices** to see both capture times and the changed OCR lines. Changes require clear, aligned readings with a shared line. When OCR cannot establish a match, the phone asks for a new photo.

In **Describe surroundings**, turn on **Announce signs** after the phone camera connects. The phone uses its device voice to read high-scoring OCR from new live photos. **Memory → Signs** shows the announced photo on the phone and lets you find the same sign and capture time on the laptop.

In **Read a sign**, the aiming guide and live hints help with light, motion, and small lettering. Turn on **Spoken framing guidance** to hear the hints in English or French. The preview checks run on the device while you aim.

On the phone, **Guided capture** speaks aiming directions and takes one photo after it sees centered, steady text. Enable it in the sign reader. WorldLens remembers the setting on the device, and **Scan another sign** starts another capture. Aiming, capture, and retry prompts use device speech. With Google HD voice enabled, WorldLens sends the sign text to Achernar for playback and uses Piper if Achernar is unavailable. **Read aloud** replays the result while it remains in memory.

For a single photo, select **Open sign camera → Read sign**. With separate consent, WorldLens covers detected faces and sends that snapshot to Azure Document Intelligence Read. The text is read as printed. Choose the matching language before opening the camera. **Repeat sign text** replays the reading.

| Component | Azure demo setup |
|---|---|
| Web app and API | Ubuntu VM with Caddy for HTTPS and one FastAPI process managed by `worldlens.service` |
| Live video | WebRTC through the VM’s authenticated coturn relay over TCP 3478. The relay connects to the private peer on the same VM. |
| Database and media | MySQL on the VM stores accounts, session metadata, OCR, detections, timestamps and questions. Protected image files are in the backend’s configured media directory. |
| Spoken questions | Whisper transcribes on the VM. CLIP and stored text help find frames, and the vision-language model answers using the selected evidence. |
| Spoken output | Piper uses Lessac for English and Siwis for French on the VM. The browser’s voice is the fallback. |

The deployed backend uses `AUTH_MODE=accounts` and `AI_MODE=local` in `backend/.env`. See [the settings example](backend/.env.example) for `DATABASE_URL`, the Azure Read settings, `PIPER_SIGN_DIR`, and the TURN host and secret settings. Keep credentials in the VM’s runtime configuration. CPU model installation uses `requirements-ai.txt` and `scripts/download_models.py`.

Phone live video through TURN and English/French sign playback have been confirmed. The full spoken-question flow in both languages and the separate laptop dashboard are part of the final acceptance pass. See the [submission checklist](docs/ASSIGNMENT_REQUIREMENTS.md) for evaluation and handoff items.

This update adds a pinned local **YOLOX-S object detector** with positions/boxes/model scores in every scan mode, original-preserving image enhancement for visual analysis, evidence-based fallback descriptions, and searchable object metadata. OCR and source-photo evidence use pixels from the protected capture. The source-only update needs one new model download; the offline update includes that model. See the linked update guide before replacing files in a running installation.

**Camera-free testing:** Live now has **Test a saved image → Upload image → Analyze image**, using the same protected analysis and memory flow. See [saved-image testing and installation](docs/V080_IMAGE_UPLOAD.md). A [generated Arabic pharmacy image](docs/test-images/arabic-pharmacy.png) is included for a first functional test. Settings also shows whether Arabic text processing is enabled on the server.

This release adds optional, experimental **Arabic camera text reading with English/French meanings**. It uses local pretrained OCR and translation models. The interface, questions and speech remain English/French. Clear printed words/signs are the first scope; Arabic-containing lines with digits are withheld because testing exposed recognition errors. Two crops must agree before a reading is accepted. See [measured results and limitations](docs/V080_ARABIC_TEXT.md).

Follow [UPGRADE_V080_WINDOWS.md](UPGRADE_V080_WINDOWS.md) to reuse your existing environment, settings and certificates, install the optional models/dependencies, and set `ARABIC_TEXT_ENABLED=true`. It defaults to false. See [v0.8 test results](docs/V080_TEST_RESULTS.md) and [current status](docs/PROJECT_STATUS.md). Windows/Samsung acceptance and broader camera accuracy remain open.

The **Live, Memory and Settings** redesign, interactive priority, verified OCR reuse, ambiguous-frame choices, activity/timing reports, independent cleanup and offline expiry are retained. See [v0.7 performance/retrieval details](docs/V070_PERFORMANCE_AND_RETRIEVAL.md).

A phone camera, a laptop, and free pretrained models. This update builds on the supplied Flutter/FastAPI project and adds **WebRTC, permission before capture, face covering, recent visual memory, and a separate web dashboard**.

The local setup uses pretrained weights from Hugging Face, RapidAI/ModelScope and OpenCV. Optional hosted services depend on the account’s eligibility and quota.

## Local Windows setup

For an existing installation, stop its backend before running the updated
[Windows runtime package](updates/WorldLens_v0.8.2_patch.zip) with that
installation's Python and `--backend` pointing to its backend directory.
From that directory, install the package's updated requirements for your
AI mode and run `scripts/init_db.py` with the same Python before restarting.
This creates the notice comparison table. The runtime package preserves
your settings, database, captures and cached models.

For a fresh installation, read [SETUP_WINDOWS.md](SETUP_WINDOWS.md), then the optional Arabic steps in [UPGRADE_V080_WINDOWS.md](UPGRADE_V080_WINDOWS.md). The quickest demo uses the phone browser on Android or iPhone and the laptop dashboard. The included Flutter client retains its v0.4 implementation; its earlier analyzer and widget-test results are historical evidence, not a new v0.8.0 run. No verified APK is included. Native iOS builds still need macOS/Xcode; the browser route works without building an iOS app.

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements-ai.txt
.venv\Scripts\python scripts/setup_env.py
.venv\Scripts\python scripts/download_models.py
.venv\Scripts\python scripts/run.py
```

Open `http://localhost:8000/app` to test a laptop camera, and `http://localhost:8000/dashboard` for the dashboard. Enter `APP_TOKEN` from `backend/.env`. For a phone on Wi-Fi, follow the HTTPS certificate steps in the setup guide before starting `scripts/run.py --lan`.

The first model download is several GB and can take a long time. It is not training. Models stay in `backend/models-cache/` and load locally afterward. Tested model revisions are pinned in `backend/model-revisions.json`. The default download excludes optional Arabic weights; use `--only arabic-ocr ar-en` after installing `requirements-arabic.txt`. Model files, secrets, certificates, captures and databases are excluded from the release ZIP.

## What changed from v0.3

- **Live video:** WebRTC sends camera video to Python `aiortc`. HTTP exchanges connection details and small commands. There is no WebSocket video transport.
- **Permission:** camera access follows explicit confirmation that everyone agrees. A separate confirmation is required if optional cloud AI is enabled. No or unclear means no capture. “Stop & delete session” stops the session and deletes all its retained frames, OCR, descriptions, embeddings and answers. Locked files remain in a durable deletion queue and are retried.
- **Face protection:** OpenCV YuNet detects faces; generously sized solid covers are applied before AI, dashboard video or image storage. It does not identify people. If processing fails, the frame is discarded. Detection is imperfect, so test with consenting people in a controlled scene.
- **Remember:** sharp, well-lit, changed frames are sampled, with one active analysis per camera and a bounded queue. All frames, including bookmarked ones, expire after 15 minutes by default. No full video is saved.
- **Local AI:** SmolVLM-500M describes images; YOLOX-S supplies possible object detections; RapidOCR reads text; OpenAI CLIP matches questions with stored images; Whisper base transcribes speech. English/French translation uses pretrained Marian models. CLIP is for retrieval, not answer generation. Generic doors/signs are outside YOLOX's fixed vocabulary; a missed detection does not establish absence.
- **Ask and hear:** select a frame or ask about the last five minutes. Replies include the evidence frame’s timestamp. With Piper configured, English and French answers use the server voices. The phone’s installed voice provides fallback playback. Browser voice recording accepts Android WebM and iPhone MP4 audio.
- **Dashboard:** open `/dashboard` on the laptop to view protected video, recent frames and questions. `/app` is the accessible phone page.
- **Database:** SQLite provides an immediate local start. MySQL remains supported for the course database deployment. Additive migration leaves existing v0.3 data intact but inaccessible to the new privacy flow until normal retention removes it; old sessions do not acquire consent automatically.

## Layout

| Folder | Purpose |
|---|---|
| `backend/app` | API, consent, WebRTC, model inference, database and retention |
| `backend/web` | Phone browser and separate dashboard |
| `backend/scripts` | Setup, model downloads, database migration, HTTPS, launch |
| `mobile` | Flutter source retained at v0.4; final native/device validation is separate |
| `cloud/space` | Optional personal Hugging Face Space source; not deployed |
| `contracts` | Generated API and scene schemas |
| `docs/V082_VISUAL_EVIDENCE.md` | Current update, checks and remaining device acceptance |
| `docs/V04_ARCHITECTURE.md` | Final architecture and limitations |

## Tests

```powershell
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ruff check .
node --test tests/web_question_history.test.cjs tests/web_redesign.test.cjs tests/web_retention.test.cjs tests/web_retrieval.test.cjs tests/web_image_upload.test.cjs tests/web_sign_and_photo_choice.test.cjs tests/web_sign_reader.test.cjs
cd ..\mobile
flutter pub get
flutter analyze
flutter test
```

Backend tests use an isolated temporary SQLite database by default. For MySQL validation, set `TEST_DATABASE_URL` to a dedicated disposable database whose name ends in `_test`; the tests reset it. Never point tests at a database you want to keep.

For a synthetic WebRTC run in environments that cannot enumerate interfaces, use `python -m pytest -q --webrtc-loopback` from `backend`. The explicit option applies only to the synthetic stream test and records loopback scope; it does not verify phone/LAN streaming. The normal discovery test is retained. See [evaluation workflow](docs/EVALUATION_WORKFLOW.md) for a camera-free HTTP runner that records actual speed/source/OCR observations and keeps unjudged answers and missing tester feedback marked as unmeasured. Its executable [test tools ZIP](updates/WorldLens_test_tools.zip) works with the existing environment without updating app source.

Run one server process only. The bounded AI worker, WebRTC peers and consent locks live in that process. Use WorldLens in a controlled classroom demo with consenting participants. Keep independent mobility aids in use for walking and crossing.

Older files under `docs/` are retained as development history. Use `docs/V082_VISUAL_EVIDENCE.md` and `docs/ASSIGNMENT_REQUIREMENTS.md` for the current code and submission checklist. Earlier logs and screenshots are historical evidence, not new v0.8.2 device validation.
