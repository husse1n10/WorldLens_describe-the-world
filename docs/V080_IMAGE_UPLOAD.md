# Saved-image testing — 8 November 2026

The browser now supports **Test a saved image → Upload image → Analyze image** on Live. It uses the existing `/analyses` endpoint and never requests camera, microphone or WebRTC access for a photo. The same selected Describe/Read/Find mode and English/French answer language apply.

## Update an existing Windows installation

Only these three runtime files changed:

- `backend/web/app.js`
- `backend/web/index.html`
- `backend/web/styles.css`

Update them together from this repository, keep your `.env`, `.venv`, models, certificates and database, then hard-refresh the app with **Ctrl+F5**. No dependencies, model downloads or database migration are needed for the upload control. Settings/footer show **v0.8.0 · Image upload** to identify the updated interface. If necessary, restart your server from the existing backend directory with `.venv\Scripts\python scripts/run.py`. Re-enter the existing app token after refreshing.

## Test without a camera

1. Connect to the laptop. In Settings, **Arabic text** shows whether the server has `ARABIC_TEXT_ENABLED=true`. Enabled is configuration, not a claim that models have loaded or that a reading is correct.
2. On Live, choose **Read text** and **English** or **Français**.
3. Under **Test a saved image**, choose a JPEG, PNG or WebP photo, up to 6 MiB and within the server's existing decoded-image limit. HEIC, PDF and other formats are not supported. The file chooser is available in Phone camera role while capture is stopped; the camera stays off.
4. Select **Analyze image**. Confirm permission for that specific image and anyone pictured. If the configured server uses cloud AI, its separate cloud agreement is also required. Cancelling leaves the previous session/memory intact and sends no image.
5. Wait for the result below the upload control. First use may take longer while models load. The protected image and result also appear in Memory.
6. Select **Ask about this image** to target that retained image. Ask “What does this sign mean?” or “Que signifie ce panneau ?”. Further photos use the same saved-image session until it is stopped or revoked. Each photo still gets its own agreement prompt.

`docs/test-images/arabic-pharmacy.png` is an included generated image containing **صيدلية**. Its intended English meaning is **Pharmacy**. It contains no people or personal data. It is a functional test fixture, not a held-out accuracy benchmark. After that test, use consented real photos with different fonts, angles, lighting and mixed scripts. Do not infer that long documents or numbers are reliable from one clear word.

## Storage and results

The client shows no raw-photo preview and creates no raw-image object URL. The file input is cleared after the attempt. File names are replaced with a generic upload name on transmission. The server validates the actual pixels, applies EXIF orientation, removes metadata, limits resolution, and covers detected faces before storage/inference. Detection is imperfect; agreement remains required.

The first saved photo starts a new image session without deleting older consented sessions; those retain their normal expiry. Later uploads can share that image session for memory questions. Memory timestamps refer to when the image was uploaded, not the photo's original capture date. The usual expiry and Stop & delete lifecycle covers uploaded frames, questions, browser result text and protected thumbnails. Closing/reloading the page clears client memory but does not itself delete retained server frames. Use Stop & delete when that is intended.

The frontend blocks concurrent uploads and camera start while an image is pending, and prevents upload in dashboard role, with a missing face-protection model, or during capture/recording. Server-side consent, stop/revocation checks, queue limits and retention remain authoritative. Pending operations recheck the active session before displaying results; a late response after revocation cannot restore an image result.

## Verification

- **62 browser-controller tests passed**, including 16 new saved-image tests. Coverage includes no device capture, image/cloud agreement, multipart options and generic naming, file/Find validation, repeated uploads, literal rendering, source selection, failed analysis, expiry, cancellation and late-response races.
- **241 backend tests passed; one existing WebRTC test failed** at this environment's `libc.getifaddrs` permission restriction before connection setup. The existing upload API's tests cover consent, privacy failure, formats/size/orientation, saved options, questions, source expiry and deletion. Logs are under `docs/audit/image-upload/`.
- JavaScript parsing and diff whitespace checks passed. The controller tests use deterministic DOM/API stubs and do not prove browser rendering, real model quality or Windows performance.
- The updated interface still needs a check in the user's browser after the three assets are installed. No real-photo OCR success, real microphone/speech result, or new camera test is claimed by these automated checks.
