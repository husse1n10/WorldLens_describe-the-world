# v0.4 validation record

Checked on Windows on 22–24 October 2026. These are development checks, not a field accuracy study or a claim of reliable navigation.

## Automated application checks

| Check | Result |
|---|---|
| Backend tests, isolated SQLite | **107 passed**; one upstream Starlette/httpx deprecation warning |
| Python Ruff checks | Passed |
| Flutter analyzer | No issues |
| Flutter tests | **38 passed**, one intentionally skipped screenshot/export test |
| Browser integration, desktop Chrome with simulated camera | Passed; no JavaScript page errors |
| Real local API integration | Passed: privacy processing, vision, OCR, 512-value CLIP embedding, English/French memory questions, speech text, revocation and physical deletion |

Backend coverage includes permission refusal before capture, separate cloud permission, no raw-image persistence, a failed face-processing operation, real aiortc publisher/viewer connections, revoked-session rejection, late-answer disposal, file deletion retry after a simulated file lock, session/time-scoped retrieval, and retention of bookmarked frames. Setup checks verify certificate SANs, no certificate overwrite, and preservation of existing configuration.

Flutter checks include consent state, clearing memory on revocation, ignoring an unfinished answer after revocation, recent-memory questions without a selected frame, accessible labels/contrast, small phone layouts and 200% text. Widget tests do not validate the native WebRTC or TTS plugins on a physical device.

Browser checks use two separate Chrome contexts as phone and dashboard. The final run uses a deterministic canvas camera source, with real browser WebRTC encoding, networking, server face processing and database operations. Chrome’s built-in fake camera stopped intermittently during repeat checks; its acquisition is not counted as a stable device test. They cover no camera request before permission, denial without opening the camera, live WebRTC video, retained protected frames, a sourced synthetic answer, a 390-pixel phone layout, deletion propagating to the dashboard, restart after deletion, and stopping when the camera track ends. The fake camera has no real person; this is not a benchmark of face detection recall.

## Real local model checks

CLIP produced a 512-value normalized embedding and scored the synthetic exit-sign image at **0.338** for the matching description and **0.168** for an unrelated description. This is a sanity check on one image, not retrieval accuracy across a dataset. Cold import/load and this check took approximately **88 seconds** on one run and **119 seconds** on another.

RapidOCR read **EXIT B** from the synthetic sign. An earlier isolated run took **2.51 seconds**; load time and competing work affect this measurement.

The one-tile CPU setting completed the vision call in **44.65 seconds cold / 5.08 seconds warm** in the observed run, versus 116.2 / 37.37 seconds before that setting. These were separate runs with differing background load, not a controlled benchmark. The faster model described the sign as “a white square with rounded corners,” illustrating lost detail and imperfect accuracy. OCR remained **EXIT B** and the OCR-grounded answer took **0.34 seconds**.

Whisper correctly transcribed “What did the exit sign say?” from computer-generated speech in **3.27 seconds**, including load. MP4/AAC and WebM/Opus versions both decoded to mono 16 kHz PCM and transcribed successfully. WebM produced “signs” instead of “sign”: transcription remains editable before asking.

French OCR questions returned **Texte détecté (peut contenir des erreurs OCR): “EXIT B”**. The first French answer, including loading both translators, took **40.0 seconds**; a warm French read-mode scene took **2.49 seconds**. A French exit-sign question translated to English correctly in **0.22 seconds**. This checks one example in each direction, not broad translation accuracy.

All inference checks used local files with Hugging Face/Transformers offline mode enabled. The pretrained weight downloads were checksum-checked, and tested revisions are included in `backend/model-revisions.json`. The download script selects these tested revisions for a fresh installation. Upstream configuration/generation warnings were nonfatal; they are not a guarantee of model quality. No model was trained and no paid inference API was used.

## Full local API flow

A separate integration run used the actual local models and an isolated SQLite database. It granted permission, uploaded the synthetic sign through the normal privacy gate, waited for the worker, verified the saved 512-value CLIP embedding, asked English and French questions through recent-memory retrieval, checked the chosen evidence frame and speech text, then revoked permission. The final assertions found no retained image files, analysis records or answer records, and the deleted image endpoint returned 404.

The capture and embedding took **38.22 seconds** including cold loading; the English question took **0.75 seconds**, and the French question **6.28 seconds**. These measurements concern this synthetic example on this development machine. The API flow and browser transport were tested separately; a physical phone connected to local AI remains a device acceptance task.

## Not yet validated on real deployment hardware

- Android APK compilation/installation, camera, device TTS, and microphone on an actual phone. The online Gradle run stalled. A diagnostic offline run resolved the Flutter/Android plugins but failed because `kotlin-compiler-embeddable:2.2.21` was not cached. No working APK is included.
- iPhone Safari over trusted LAN HTTPS and native iOS compilation (requires macOS/Xcode).
- Real people, low light, missed faces, voice accents, screen readers and multilingual usability with participants.
- A MySQL server deployment; automated backend tests used SQLite.
- A live Hugging Face Space/account, cloud quota, or remote host deletion. Optional source is included; no Space was deployed.
- Public-internet connectivity/TURN, multiple server workers, production load, and sustained CPU/RAM usage over a long session.

Use the device checklist in `SETUP_WINDOWS.md` before presenting. Record failures and observed timing; do not interpret a completed model call as a correct description. All screenshots and synthetic results are labelled demo evidence.

Evidence: [model and browser records](audit/v04/), [dashboard preview](previews/v04/browser-dashboard.png), [phone preview](previews/v04/browser-phone.png).
