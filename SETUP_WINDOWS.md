# Windows setup — v0.4, $0 and no training

**For an existing v0.4 installation, use [UPGRADE_V042_WINDOWS.md](UPGRADE_V042_WINDOWS.md).** This original setup guide covers a fresh installation; current patch validation is in [docs/V042_TEST_RESULTS.md](docs/V042_TEST_RESULTS.md).

Use a 16 GB laptop, Python 3.13, and a phone on the same Wi-Fi. No GPU, paid account or model training is required. Allow several GB of disk space for downloaded models and Python packages. Keep the laptop awake during the demo.

## 1. Install the backend

Open PowerShell in the extracted project folder:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements-ai.txt
.venv\Scripts\python scripts/setup_env.py
.venv\Scripts\python scripts/download_models.py
```

`setup_env.py` never overwrites an existing `.env`. If you already have a v0.3 environment, back it up and merge settings from `.env.example`; use `AI_MODE=local`, `MODEL_CACHE=models-cache`, and `AUTO_INITIALIZE=true`. Keep `APP_TOKEN` private. Do not paste it into a public repository or a shared screenshot.

Model downloads are public and do not need an API key. The script records exact Hugging Face revisions in `models-cache/manifest.json`, and rerunning it resumes the same revisions. A slow connection can take a long time. To check only streaming first, install core requirements plus `huggingface_hub`, run `download_models.py --only privacy`, and temporarily set `AI_MODE=demo`. **Demo answers are labelled synthetic and do not describe the camera.** Return to local mode after the full download.

The default SQLite database is `backend/world.db`. It creates/migrates automatically on launch. Everything remains on the laptop in local mode. Existing installed device voices may use their platform’s speech service; install an offline English/French voice when offline operation matters.

## 2. Try the laptop camera

```powershell
.venv\Scripts\python scripts/run.py
```

Open `http://localhost:8000/app`. Enter the `APP_TOKEN` from `.env`. Choose a capture mode and language, then start with permission. Allow the browser camera permission only after everyone in the scene agrees. First inference includes model loading and may be slow.

Use a well-lit sign or everyday object. The interface displays honest errors if a required model is missing; it never silently switches to a paid endpoint. OCR and tentative descriptions can be wrong. This is not a navigation aid.

## 3. Connect Android or iPhone with trusted HTTPS

A phone browser does not permit camera access on an ordinary `http://192.168...` page. Use a local certificate trusted by your own test devices.

1. Find the laptop’s Wi-Fi IPv4 address in Windows Settings → Network & internet → Wi-Fi → properties (for example `192.168.1.20`). Keep this address stable for the demo.
2. Stop the server, then create its certificate using your actual address:

```powershell
.venv\Scripts\python scripts/create_dev_certificate.py --host 192.168.1.20
```

3. Transfer **only** `backend/certs/world-demo-ca.crt` to your own phone. Never transfer either `.key` file. The script does not install or trust certificates automatically.
4. On iPhone, install the downloaded certificate profile in Settings, then enable full trust for “Describe the World demo CA” under Settings → General → About → Certificate Trust Settings. Menu names can vary by iOS version.
5. On Android, install the certificate as a CA certificate using Settings → Security / Encryption & credentials → Install a certificate. The path varies by manufacturer. Use Chrome and confirm that the HTTPS page opens without a certificate error.
6. For the laptop dashboard, import this dedicated demo CA into the current user’s Trusted Root Certification Authorities using the Windows certificate installer. Trust only the CA you just generated.
7. Start the HTTPS server:

```powershell
.venv\Scripts\python scripts/run.py --lan
```

8. On the phone open `https://192.168.1.20:8000/app`; on the laptop open the same base URL with `/dashboard`. Enter the same app token on both devices. Start the phone, refresh dashboard sessions, and open the live session.

Use a private Wi-Fi network. If Windows asks about Python network access, allow your private network for this demo. Both TCP port 8000 and WebRTC’s negotiated UDP traffic must pass between the devices. Guest Wi-Fi/client isolation, VPNs and university network policy may prevent connections even when the page loads. No public TURN relay is included; arbitrary internet connections are outside this free LAN setup.

Certificates expire (server: 60 days, CA: 90 days). A changed laptop IP also needs a replacement server certificate. The script refuses to overwrite existing certificates: back up the dedicated `certs` folder before regenerating, then trust the new CA on the test devices. Remove this demo CA from device trust stores when the project is finished.

## 4. Use the existing Flutter app

```powershell
cd ..\mobile
flutter pub get
flutter analyze
flutter test
flutter run
```

In Settings, disable Demo mode and enter the trusted HTTPS backend URL and app token. Choose English or French. The Live screen requests consent before opening the camera. It streams WebRTC video, polls protected results and uses device speech. Leaving Live or putting the app in the background stops the camera; unexpired memory remains available for questions. The delete action revokes permission and clears the session.

The Android debug manifest permits user CA certificates for platform networking. Dart-owned HTTP connections can behave differently, so certificate trust still needs a real-device check; if the API connection fails, use the phone browser or system-trusted HTTPS. Do not disable TLS verification. See [Flutter’s distinction between platform and Dart sockets](https://docs.flutter.dev/release/breaking-changes/network-policy-ios-android). Native iPhone builds require a Mac and Xcode; on Windows use the browser client for iPhone.

## 5. Optional MySQL

Create a dedicated database and limited user using your local MySQL administration tool. Set `.env` to:

```text
DATABASE_URL=mysql+mysqlconnector://world_app:URL_ENCODED_PASSWORD@127.0.0.1:3306/describes_world?charset=utf8mb4
AUTO_INITIALIZE=true
```

Alternatively set `AUTO_INITIALIZE=false` and run `python scripts/init_db.py` with this environment. Back up an existing database before migration. The additive migration preserves old records; old raw captures are labelled legacy and blocked from API/model access. All captures are ultimately removed by retention. This update was tested with SQLite; use the dedicated `_test` database test run before presenting a MySQL deployment.

## 6. Optional Hugging Face cloud

Default local inference is the dependable $0 route. `cloud/space/` contains optional Space source. Use it only if your own Hugging Face account offers eligible $0 hosting and sufficient quota; do not select paid hardware or Inference Providers. No Space has been deployed by this project.

Set `AI_MODE=hf_space`, `HF_SPACE=your-account/your-space`, and a backend-only `HF_TOKEN` if required. Restart and start a new session with explicit cloud consent. Only the image description/answer model moves to the Space; privacy masking, OCR, CLIP retrieval and Whisper remain local. Quota errors are displayed. There is no paid fallback.

## Demo checklist

- Every participant agrees; refusal keeps the camera off.
- A readable sign appears in retained frames, with a timestamp and OCR text.
- A question about a recent sign retrieves a source frame; a missing source produces uncertainty.
- English and French text and device speech work on your actual phone.
- Dashboard video shows protected frames and stops when consent is revoked.
- “Someone said no” clears frames and answers; retry if physical file deletion is reported pending.
- A saved frame still expires after the configured retention period.
- Record observed latency and mistakes honestly; do not promise perfect face detection or descriptions.
