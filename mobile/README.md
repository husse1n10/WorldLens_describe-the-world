# Flutter client

Use the root `SETUP_WINDOWS.md` for installation, USB forwarding and run commands. Android is the primary target; iOS is an unverified scaffold. The app starts in synthetic demo mode. Heavy inference runs remotely through the backend.

Run `flutter pub get`, `flutter analyze`, `flutter test` and `flutter run -d YOUR_DEVICE_ID`. Avoid `flutter create .`; it could overwrite customized Android permissions, Gradle settings and icons.
