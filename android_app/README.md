# WorldLens Android

This Kotlin and Jetpack Compose client is the first native Android build. It connects to the WorldLens v0.8.2 backend in local AI mode, publishes rear camera video to the protected laptop dashboard, and asks questions about recent frames. The phone speaks answers in English or French using an installed offline voice.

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
4. Choose **Start with permission** and confirm consent before granting Android camera access. Open `/dashboard` on the laptop, refresh sessions and open the phone's session.
5. Aim at a clear sign until the laptop has stored a frame. Choose English or French, tap **Record question**, ask what the sign says, then tap **Stop recording and ask**. WorldLens also accepts typed questions. It offers a choice when more than one stored frame matches and gives the evidence time for a sourced answer.

**Stop camera** ends capture and leaves recent memory available. **Stop & delete session** revokes consent and requests deletion. Complete that step to start another session from this app. Leaving the app ends the camera and discards any recording in progress. The recording is limited to a short clip and is sent only to the connected laptop for transcription.

## Device checks

The debug APK build and Android lint can be checked with `assembleDebug` and `lintDebug`. Physical Android and TalkBack checks are pending. Verify live dashboard video, microphone denial and retry, audible English and French answers, recall of an earlier frame, leaving the app, network loss, and deletion. Install the desired offline voices in Android text-to-speech settings if playback reports that they are missing. This milestone covers a foreground native client. Live Find direction and measured distance have separate device checks.
