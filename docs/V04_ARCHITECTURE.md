# v0.4 implementation architecture

The default is a single laptop server, with the phone and laptop dashboard on the same private Wi-Fi. It uses downloaded pretrained models. There are no training jobs and no paid API calls in this configuration.

```mermaid
flowchart TD
    Consent[Everyone agrees to the session] --> Phone[Phone browser or Flutter camera]
    Phone -->|WebRTC video| Python[FastAPI + aiortc on laptop]
    Python --> Privacy[YuNet face detection + solid face covers]
    Privacy -->|Protected WebRTC video| Dashboard[Web dashboard]
    Privacy --> Select[Sharpness + lighting + change selection]
    Select --> Worker[One local AI worker]
    Worker --> OCR[RapidOCR text]
    Worker --> VLM[SmolVLM descriptions]
    Worker --> CLIP[OpenAI CLIP embeddings]
    OCR --> Memory[SQLite or MySQL + protected JPEG files]
    VLM --> Memory
    CLIP --> Memory
    Voice[Push-to-talk or typed question] --> Whisper[Local Whisper transcription]
    Whisper --> Search[Current session + time + OCR / CLIP retrieval]
    Search --> Memory
    Memory --> Answer[Grounded short answer with source timestamp]
    Answer --> TTS[Phone installed speech voice]
    Denied[Someone refuses / revokes] --> Stop[Stop stream + revoke session]
    Stop --> Delete[Delete images + OCR + embeddings + Q&A]
```

## Responsibilities

- `app/streaming.py` continuously drains received video into a latest-frame slot. It never queues a whole recording. The outgoing viewer queue holds at most one protected frame. The AI sampling interval defaults to four seconds; each session can have only one queued/running analysis. A clear unchanged scene is refreshed at most once per minute so recent memory does not become empty during a static view. CPU inference does not run on the server event loop.
- `app/privacy.py` masks all detected faces before frame selection, storage, model input or dashboard output. It deliberately uses generous solid masks instead of a weak blur. Neither identity recognition nor persistent person tracking is performed. A detector failure stops processing. Missed detections remain a limitation; the controlled demo must use consenting people.
- `app/consent.py` separates pending, allowed and revoked consent. Cloud permission is separate. A stopped stream can still answer from unexpired allowed memory; a revoked session cannot. Revocation invalidates late result commits. File deletion failures retain a filename-only retry record in the database.
- `app/local_models.py` runs models serially on CPU. The local vision processor uses a single 512-pixel tile rather than enlarging every image to many tiles; this trades some visual detail for usable CPU latency. CLIP embeds images/questions; it does not generate language. SmolVLM produces tentative observations; object labels are extracted conservatively from its descriptions, not claimed as precise bounding-box detections. OCR evidence is independent. French questions/descriptions use pretrained English/French translation models; OCR text is quoted as detected.
- `app/memory.py` searches only consented completed protected frames in the requested session and recent time window. It combines CLIP similarity with literal OCR/description overlap and shows the chosen source timestamp. The similarity cutoff is a heuristic, not a calibrated confidence probability. An unrelated or unavailable source produces uncertainty.
- `app/worker.py` enforces rolling retention and the frame count cap. Bookmarking does not bypass retention. Legacy unprotected data is inaccessible and ages out. Answer records are deleted with their source frames.
- `backend/web` serves `/app` and `/dashboard`. The shared access token is held in browser tab memory. Flutter uses platform secure storage. Browser microphone recordings are short, explicitly initiated, converted in memory and discarded after transcription. Local processing does not require internet after setup.

## Deliberate limits

This is a one-process classroom prototype, not a public hosted service. Start it with `scripts/run.py`; do not add multiple workers. No public TURN service is bundled. University guest Wi-Fi, client isolation and firewalls can prevent peer connections; use a permitted private LAN. HTTPS signaling/camera permissions and WebRTC media are separate requirements.

Raw video necessarily reaches the laptop decoder in memory before masks can be applied. It is not saved as video. Protected images can still reveal clothing, places or text, and face detection can miss faces. Do not treat the masking feature as permission to test on people who refuse. The refusal path stops capture and deletes the session.

Revocation prevents new work and discards unfinished results. Already delivered information cannot be recalled from human viewers or an external cloud host. If optional cloud mode is selected, the consent text explicitly describes that limitation. Cloud quota failure is an error; there is no automatic paid fallback.

CPU speed depends on the laptop and scene. The first inference loads models and is slower. Generation is limited to 80 new tokens and the queue is bounded. The application is for descriptions of recorded evidence; it cannot determine that a route or crossing is safe and must express uncertainty.

## Primary references

- [aiortc API](https://aiortc.readthedocs.io/en/latest/api.html)
- [OpenAI CLIP model card](https://huggingface.co/openai/clip-vit-base-patch32)
- [SmolVLM-500M model card](https://huggingface.co/HuggingFaceTB/SmolVLM-500M-Instruct)
- [OpenCV YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- [Hugging Face Spaces documentation](https://huggingface.co/docs/hub/spaces-overview)

Exact downloaded revisions are recorded by `scripts/download_models.py` in the local model manifest. Current free cloud eligibility must be checked in the account before deployment; the project does not require cloud hosting.
