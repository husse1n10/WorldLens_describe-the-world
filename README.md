> v0.8.2: see [object evidence, image enhancement and validation](docs/V082_VISUAL_EVIDENCE.md) and [Windows update](UPGRADE_V082_WINDOWS.md). Source/components are tested; final Windows/phone acceptance remains open. The earlier [v0.8.1 Windows baseline](docs/V081_WINDOWS_BASELINE.md) is retained as development evidence.

# WorldLens — v0.8.2

This update adds a pinned local **YOLOX-S object detector** with positions/boxes/model scores in every scan mode, original-preserving image enhancement for visual analysis, evidence-based fallback descriptions, and searchable object metadata. It keeps OCR on the original protected pixels. The source-only update needs one new model download; the offline update includes that model. See the linked update guide before replacing files in a running installation.

**Camera-free testing:** Live now has **Test a saved image → Upload image → Analyze image**, using the same protected analysis and memory flow. See [saved-image testing and installation](docs/V080_IMAGE_UPLOAD.md). A [generated Arabic pharmacy image](docs/test-images/arabic-pharmacy.png) is included for a first functional test. Settings also shows whether Arabic text processing is enabled on the server.

This release adds optional, experimental **Arabic camera text reading with English/French meanings**. It uses local pretrained OCR and translation models. The interface, questions and speech remain English/French. Clear printed words/signs are the first scope; Arabic-containing lines with digits are withheld because testing exposed recognition errors. Two crops must agree before a reading is accepted. See [measured results and limitations](docs/V080_ARABIC_TEXT.md).

Follow [UPGRADE_V080_WINDOWS.md](UPGRADE_V080_WINDOWS.md) to reuse your existing environment, settings and certificates, install the optional models/dependencies, and set `ARABIC_TEXT_ENABLED=true`. It defaults to false. See [v0.8 test results](docs/V080_TEST_RESULTS.md) and [current status](docs/PROJECT_STATUS.md). Windows/Samsung acceptance and broader camera accuracy remain open.

The **Live, Memory and Settings** redesign, interactive priority, verified OCR reuse, ambiguous-frame choices, activity/timing reports, independent cleanup and offline expiry are retained. See [v0.7 performance/retrieval details](docs/V070_PERFORMANCE_AND_RETRIEVAL.md).

A phone camera, a laptop, and free pretrained models. This update builds on the supplied Flutter/FastAPI project and adds **WebRTC, permission before capture, face covering, recent visual memory, and a separate web dashboard**.

**No training and no paid API are required.** Pretrained weights come from their publishers through Hugging Face, RapidAI/ModelScope and OpenCV. The default runs on your laptop; Hugging Face cloud hosting is optional and depends on your account’s free eligibility and quota.

## Start here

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
- **Ask and hear:** select a frame or ask about the last five minutes. Replies include the evidence frame’s timestamp. The phone’s installed voice reads answers aloud. Browser voice recording accepts Android WebM and iPhone MP4 audio.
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
node --test tests/web_question_history.test.cjs tests/web_redesign.test.cjs tests/web_retention.test.cjs tests/web_retrieval.test.cjs tests/web_image_upload.test.cjs
cd ..\mobile
flutter pub get
flutter analyze
flutter test
```

Backend tests use an isolated temporary SQLite database by default. For MySQL validation, set `TEST_DATABASE_URL` to a dedicated disposable database whose name ends in `_test`; the tests reset it. Never point tests at a database you want to keep.

For a synthetic WebRTC run in environments that cannot enumerate interfaces, use `python -m pytest -q --webrtc-loopback` from `backend`. The explicit option applies only to the synthetic stream test and records loopback scope; it does not verify phone/LAN streaming. The normal discovery test is retained. See [evaluation workflow](docs/EVALUATION_WORKFLOW.md) for a camera-free HTTP runner that records actual speed/source/OCR observations and keeps unjudged answers and missing tester feedback marked as unmeasured. Its executable [test tools ZIP](updates/WorldLens_test_tools.zip) works with the existing environment without updating app source.

Run one server process only. The bounded AI worker, WebRTC peers and consent locks live in that process. This is a classroom LAN prototype, not a multi-user public service. It must not be used to decide whether walking or crossing is safe.

Older files under `docs/` are retained as development history. Use `docs/V082_VISUAL_EVIDENCE.md` and `docs/ASSIGNMENT_REQUIREMENTS.md` for the current code and submission checklist. Earlier logs and screenshots are historical evidence, not new v0.8.2 device validation.
