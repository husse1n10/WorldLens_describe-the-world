# WorldLens

WorldLens is an assistive camera app for people who are blind or have low vision. Ask what is in view, read a sign aloud, find an object, or ask about something the camera saw earlier. The Android app gives spoken feedback, and a separate browser dashboard lets an authorized helper see a session the user has chosen to share.

Built for the Multimedia Database and Image Processing course at Antonine University. WorldLens provides visual information in a controlled setting. Continue using independent mobility aids when walking or crossing.

## Try the Azure demo

| Interface | Where to start |
| --- | --- |
| Android app | Build from [`mobile/`](mobile/README.md). The app defaults to the Azure demo backend. If you need to enter it manually, use `https://worldlens-demo.francecentral.cloudapp.azure.com` as the **Backend URL** in Settings. |
| Phone browser | Open the [browser app](https://worldlens-demo.francecentral.cloudapp.azure.com/app) as an alternative to installing the Android app. |
| Helper dashboard | Open the [admin dashboard](https://worldlens-demo.francecentral.cloudapp.azure.com/admin-dashboard) and sign in with an account that has access to the shared session. |
| Service health | Check the [public health endpoint](https://worldlens-demo.francecentral.cloudapp.azure.com/health). |

**Try visual memory on Android**

1. Sign in with a WorldLens account, open the live camera, and confirm consent before streaming. Enable **Share this session with a dashboard administrator** if you plan to show the protected dashboard view.
2. Point the camera at a clear, well-lit sign. Hold it steady until an analyzed capture appears in **Memory**.
3. Move the camera away and use **Ask a question**. Try “What did the sign say earlier?”
4. Open **Memory** to review the answer and, when available, the source capture and its timestamp. On a shared session, an authorized helper can open the session in the dashboard.

The app also has a synthetic demo mode for trying the interface without a live backend. Use a connected session to test real camera analysis.

## How it works

```mermaid
flowchart LR
    phone["Android app or phone browser"]
    api["FastAPI on Azure"]
    data["Capture records and protected images"]
    dashboard["Helper dashboard"]
    phone -->|"WebRTC camera video via coturn"| api
    phone -->|"HTTPS setup, voice recordings, and questions"| api
    api -->|"Answers and audio when available"| phone
    api --> data
    api -->|"Shared, protected preview"| dashboard
```

| Part | Implementation |
| --- | --- |
| Android and dashboard | Flutter and Dart on the phone. React and TypeScript in the admin dashboard. |
| API and streaming | Caddy handles HTTPS on the Azure Ubuntu VM, with FastAPI served by Uvicorn under `worldlens.service`. Python `aiortc` receives WebRTC camera video through the configured coturn relay. |
| Vision and text | SmolVLM-500M describes scenes and helps answer visual questions. YOLOX-S detects supported objects and estimates their positions in the image. RapidOCR reads visible text. |
| Visual memory | The backend selects useful frames and skips near-duplicates. It searches recent eligible captures using text evidence and CLIP similarity, then answers from the selected evidence or asks for clarification when appropriate. |
| Speech | Whisper can transcribe questions on the VM. The phone plays available server-generated speech or uses its installed voice. |
| Storage | MySQL stores records on Azure. SQLite is the default for local development. Protected capture files live in the configured media directory. |

Azure Document Intelligence Read and Azure Vision are optional integrations for [text reading](UPGRADE_AZURE_READ_WINDOWS.md) and [image descriptions](UPGRADE_AZURE_VISION_WINDOWS.md). The project also documents [experimental local Arabic OCR](docs/V080_ARABIC_TEXT.md) and [optional cloud voice output](backend/CHIRP_TTS.md).

### Consent and retention

The app asks for consent before capturing and lets the user choose whether to share the session. The backend covers detected faces in frames before analysis, storage, or dashboard delivery. Face detection can miss people, so demonstrate with consenting participants. Optional cloud processing requires its own consent. The backend keeps selected frames for **15 minutes by default** and does not save full video. **Stop and delete session** ends the session and removes its retained data.

## Run or build from source

Clone the repository and enter its root before running the commands below.

### Backend on Windows

Use Python 3.13 and follow the [Windows setup guide](SETUP_WINDOWS.md) for configuration, local camera access, and trusted HTTPS when connecting a phone over Wi-Fi.

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements-ai.txt
.venv\Scripts\python scripts/setup_env.py
.venv\Scripts\python scripts/download_models.py
.venv\Scripts\python scripts/run.py
```

Open `http://localhost:8000/app` on the same computer. The default local configuration uses an app token from `backend/.env`. See [the configuration example](backend/.env.example) and the [account-mode guide](docs/ACCOUNTS_WINDOWS.md) for alternatives. Keep environment files and signing credentials out of Git.

The first model download takes several GB. The backend uses pretrained weights and runs as a single process because live WebRTC peers and the analysis queue are held in memory. To test without live video, use the [saved-image workflow](docs/V080_IMAGE_UPLOAD.md). To update an existing Windows installation, follow the [v0.8.2 upgrade guide](UPGRADE_V082_WINDOWS.md).

### Android app

Install the Flutter and Android tools listed in the [Android build guide](mobile/README.md). Then run:

```sh
cd mobile
flutter pub get
flutter run
```

For a test APK, use `flutter build apk --debug`. For distribution, use a properly signed release build as described in the Android guide.

### Admin dashboard

The backend serves the bundled dashboard at `/admin-dashboard`. To develop the dashboard with Vite, start the backend on port 8000, then run the following with Node.js 22.12 or newer:

```sh
cd dashboard
npm ci
npm run dev
```

See the [dashboard guide](dashboard/README.md) for building and refreshing the bundled assets.

## Tests and project documentation

| To check | Where to start |
| --- | --- |
| Backend | From `backend/`, install [development requirements](backend/requirements-dev.txt) in the virtual environment and run `python -m pytest -q`. By default, tests use a temporary SQLite database. |
| Android | From `mobile/`, run `flutter analyze` and `flutter test`. |
| Dashboard | From `dashboard/`, run `npm ci` and `npm run build`. |
| Evaluation and submission | [Evaluation workflow](docs/EVALUATION_WORKFLOW.md), [device acceptance](docs/DEVICE_ACCEPTANCE.md), and [course requirements](docs/ASSIGNMENT_REQUIREMENTS.md). |
| Architecture and development evidence | [Architecture](docs/ARCHITECTURE.md), [v0.8.2 visual evidence](docs/V082_VISUAL_EVIDENCE.md), and [third-party models and libraries](docs/THIRD_PARTY.md). |

Automated tests and component measurements cover specific scenarios. Use the device acceptance checklist to validate the full camera, voice, and dashboard workflow for your phone and network.

## Team

| Team member | Main contributions |
| --- | --- |
| **Rony Abou Ezzi** | Web dashboard and MySQL database, plus image processing, frame selection, and the Android closed-door warning. |
| **Hussein Hamdan** | Android app integration and builds, accessible camera and voice controls, Azure deployment, and protected dashboard features. |
| **Georges Abd El Sater** | AI models, the multimedia database, and visual memory retrieval for questions about earlier scenes. |
