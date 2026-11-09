# WorldLens Android

WorldLens Android 0.2.1 adds a live phone preview to **Read**, **Find**, and **Recall**. The Kotlin app uses the v0.8.2 backend in local AI mode, publishes rear camera video to the protected laptop dashboard, and speaks in English or French using an installed offline voice.

## Build and install

Use Android Studio with a JDK 17 or newer and Android SDK Platform 36. The app supports Android 8.0 and newer. Open the `android_app` directory as the project. Run the command below from PowerShell in that directory.

```powershell
.\gradlew.bat :app:assembleDebug
```

The APK is at `app\build\outputs\apk\debug\app-debug.apk`. Android Studio can install and launch the debug build on a USB-connected phone. Use the same signing key for subsequent updates to that installation.

## Connect to the existing server

1. Keep the phone and Windows laptop on the same Wi-Fi network. Start the existing backend with `.\.venv\Scripts\python scripts/run.py --lan`.
2. Use the same demo CA the Android browser already trusts. The debug build accepts Android's user-installed CAs and verifies the hostname or IP in the certificate. Release builds use the system trust store.
3. Open WorldLens and enter the backend origin, for example `https://192.168.1.20:8000`, and the existing app token. Enter both values in the app. The token stays in memory.
4. Choose **Start with permission** and confirm consent before granting Android camera access. The live preview displays the rear camera on the phone. Tap **Hide camera preview** to collapse it. Open `/dashboard` on the laptop, refresh sessions and open the phone's session to see the protected feed.
5. Choose English or French and select a task.

## Read, Find, and Recall

| Task | Use it on the phone |
| --- | --- |
| **Read** | Aim at a sign or label and tap **Read sign**. WorldLens takes a fresh snapshot and reads from that exact protected image. Arabic sign reading follows the laptop’s existing OCR settings. |
| **Find** | Pick a chair, bottle, cup, book, or backpack, or say its name. Hold the phone steady. WorldLens checks for a possible match and reports its side relative to the camera view. |
| **Recall** | Record or type a question about the last five minutes. If several frames match, choose a frame. WorldLens gives the evidence time in the interface and the frame’s age in speech. |

Read and Find take a snapshot from the running camera and use the backend’s existing face covering, OCR, and detector pipeline. The snapshot joins temporary memory. Android uses the backend’s Read scan mode for background sampling, which keeps OCR, object metadata, and visual search available without running a caption for each frame.

Find uses scored YOLOX boxes and withholds cues for weak detections, ambiguous positions, and poor views. It compares the current camera image against the snapshot after analysis. A changed or rotated view can make the direction uncertain. A cue expires 12 seconds after capture, and playback needs at least two seconds before that deadline. These limits and the image comparison are classroom defaults awaiting phone measurements. Find cues appear in the app. Read and Recall answers appear in the dashboard’s question history.

**Stop camera** ends capture and leaves recent memory available. **Stop & delete session** revokes consent and requests deletion. Complete that step to start another session from this app. Leaving the app ends the camera and discards any recording in progress. The recording is limited to a short clip and is sent only to the connected laptop for transcription.

## Device checks

Run `testDebugUnitTest`, `assembleDebug`, and `lintDebug` for host checks. Physical Android and TalkBack checks are pending. Check live video, a clear sign, a supported object on each side, movement during Find, recall of an earlier frame, English and French audio, network loss, and session deletion. Install the desired offline voices in Android text-to-speech settings if playback reports that they are missing.
