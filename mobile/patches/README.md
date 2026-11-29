# Android camera preview patch

`WorldLens-Android-Camera-Preview.patch` is the source change used for the tested WorldLens Camera Preview Fix APK. It gives each session a fresh renderer and connects that renderer to the exact protected WebRTC track.

Apply it from the root of the Adaptive Voice Preview source checkout. That version has `_startProtectedPreview` in `mobile/lib/live_page.dart`. The Android app on this pull request's base branch uses a local camera renderer. The patch requires the newer source.

```bash
git apply --check /path/to/WorldLens-Android-Camera-Preview.patch
git apply /path/to/WorldLens-Android-Camera-Preview.patch
```
