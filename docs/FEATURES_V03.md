# v0.3 — assistance features

The requested features are implemented in the source, API, database workflow and Flutter dashboard. Real-world accuracy is **not established**: a compatible remote model and physical Android phone still need testing. Demo mode never analyzes your surroundings.

## What was added

| Feature | Current behavior | Limit |
|---|---|---|
| Obstacles | Visible objects, camera-relative left/center/right, evidence and uncertainty | No distance, collision prediction or clear-path decision |
| Stairs, steps, ramps, curbs | Structured categories and visible up/down appearance | No depth measurement; objects outside the frame remain unknown |
| Doors and handles | Open/closed/partly open/unknown; handle position | A closed door is not classified as locked |
| Restrictions and warnings | Visible text, meaning and observation alerts | Does not establish that you crossed a boundary |
| Entrances and rooms | Visible entrance/room observations and labels | No indoor navigation map |
| Elevators and buttons | Visible observations and readable button text | Cannot determine operation or which button to press safely |
| Seats, people and animals | Visible category, position and evidence | No identity, emotion or movement inference |
| Find an object | Named target and possible match/not identified/uncertain result | “Not identified” does not mean absent; no personal-object recognition |
| Read text/products | Read mode prioritizes returned text; product observations supported | VLM-based; no separate OCR or barcode database |
| Image-quality guidance | Model-reported darkness, blur, glare, covered lens and framing | Requires an AI response; not immediate on-device quality detection |
| Traffic-signal appearance | Optional pedestrian/vehicle/unknown type and visible color/symbol | Experimental, off by default; no crossing instructions |
| Commands | Describe, Read, Find, Repeat and Stop in English/Arabic/French | Push-to-talk or typed commands; no always-listening wake word |
| Speech | Short prioritized automatic speech; optional full speech; manual repeat | Requires compatible hosted TTS or the phone screen reader |
| Haptics and repeat control | Optional generic caution vibration; 30/60/120-second cooldown | Not directional navigation or reliable obstacle tracking |
| Status | Camera pause/ready, network loss/recovery and aged-result announcement | Last successful capture stays visible with its timestamp |

These are capabilities requested from one pretrained VLM, not independently trained detectors. Models can miss categories or return malformed JSON. Failed analyses remain failures; unreturned observations are not treated as a clear scene.

## Try the controls

1. Complete the Windows setup and backend connection.
2. Select **Describe**, **Read**, or **Find** on Live. For Find, enter an object such as “blue bag”.
3. Tap **Start camera**, then **Scan now**. Automatic scans remain optional, with a default interval of 60 seconds after the preceding result.
4. Read the captured-image dashboard: quality guidance, target result, observations, evidence, uncertainty, text/signs and limitations. Save a result to keep it in MySQL history.
5. In Settings, choose English, Arabic or French, brief/full speech, optional vibration, and cooldown. Save & connect applies these settings.
6. Configure STT to use **Voice command**. Tap to start and again to finish; recordings stop at 15 seconds. A recognized Live command executes after transcription. On Ask AI, the transcript remains editable before submitting the question.
7. Use Repeat or the global Stop spoken audio button. A typed Stop command stops speech; it does not pause the camera. Pause camera is a separate control.

| Action | English | Arabic | French |
|---|---|---|---|
| Describe | Describe the scene | صف المشهد | Décris la scène |
| Read | Read the text | اقرأ النص | Lis le texte |
| Find | Find my bag | ابحث عن حقيبتي | Où est mon sac ? |
| Repeat | Repeat | كرر | Répète ça |
| Stop speech | Stop speaking | وقف الحكي | Arrête |

Matching uses an explicit phrase list, not general intent understanding. Nonmatching phrases report an error instead of guessing a device action. Ask AI remains available for image-grounded questions.

## Feedback and language scope

Brief Describe speech prioritizes quality guidance and up to two observation alerts. Read speech returns up to five text segments; Find speech reports the target result. Responses identify themselves as recorded images. Manual full speech remains available.

Matching normalized observation fingerprints are suppressed for the chosen cooldown, within the current app session. Wording changes can produce new fingerprints. Dashboard entries are never removed by cooldown. Automatic full speech falls back to brief when suppressing repeats, because the free-form description might repeat them. Haptics default to off and are limited to new caution findings.

Results become stale at 60 seconds from capture, including AI/network time. Already-stale results do not trigger automatic narration or caution vibration. While foregrounded, a 15-second timer checks connection status and announces newly stale results. Manual rereading of recorded results remains possible. Automatic capture waits for analysis and then the selected interval; it is not a guaranteed one-capture-per-minute rate.

The language setting reaches vision, transcription and speech adapters. Core scan/command/status labels and deterministic messages are translated; Arabic observations use right-to-left layout. Navigation/setup and some explanatory/error text remain English. This is **not complete application localization**. Provider language quality, Arabic dialect transcription and voices remain to be evaluated. Selecting a language cannot add support the model lacks.

Traffic signal messages use constrained type/state/position values. Additional free-form signal detail is discarded. Prompts and a limited multilingual crossing-question guard discourage movement instructions; these controls do not make model output reliable or guarantee safe language in every response. Evaluate static signal photos, not road-crossing scenarios.

## Upgrade an existing v0.2 installation

1. Stop Uvicorn and the app. Back up MySQL and the backend media directory.
2. Extract v0.3 to a new folder. Copy your private backend `.env` into it; retain/copy existing media and preserve `MEDIA_DIR` if customized. Keep the previous installation until the upgrade works.
3. As MySQL administrator, temporarily grant schema permissions:

```sql
GRANT CREATE, INDEX, REFERENCES, ALTER ON describes_world.* TO 'world_app'@'localhost';
```

4. Prepare the new backend Python environment as in SETUP_WINDOWS.md, then run from backend:

```powershell
.\.venv\Scripts\python.exe scripts\init_db.py
```

5. Revoke temporary permissions:

```sql
REVOKE CREATE, INDEX, REFERENCES, ALTER ON describes_world.* FROM 'world_app'@'localhost';
```

6. Start the backend with one worker. From mobile, run `flutter pub get`, then `flutter run` for your phone. Reconnect in Settings.

The additive migration creates nullable JSON `analyses.request_options` if missing and preserves existing rows. Repeated execution is tested. Old captures render their old fields; new scans store their task/language. The mobile app requires API schema version 3. Do not reset the database for this upgrade.

## What remains

Connect/evaluate a real hosted VLM, then optional STT/TTS. Build/install on Android and complete DEVICE_ACCEPTANCE.md, including TalkBack, audio interruptions and long sessions. Confirm CLIP, actual video processing and restricted-zone requirements when the professor supplies the PDF. There is no new local-model, GPU or training dependency.
