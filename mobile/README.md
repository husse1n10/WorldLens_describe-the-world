# WorldLens for Android

The Android app is built from this directory. Its application ID is
`org.aidescribesworld.ai_describes_world`. The app supports a synthetic demo
and can connect to a WorldLens backend for live sessions.

Use Flutter 3.47.6, Android SDK 36, and the tooling in the root
`SETUP_WINDOWS.md`. From this directory, run:

```sh
flutter pub get
flutter analyze
flutter test
flutter build apk --release
```

The Android release build requires a private release signing key for
distribution. Sign the release APK with your project's keystore and keep the
keystore and its credentials outside Git. Reuse that key for future updates.

iOS is an unverified scaffold.
