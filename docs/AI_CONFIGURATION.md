# Connect remote AI

No weights or training code are required on your laptop. Choose a hosted pretrained open-source VLM that supports image chat and JSON output. Hosting can be paid or quota-limited even when weights are open-source.

The adapter calls `POST <VLM_BASE_URL>/chat/completions`, sending system instructions and a user message with a JPEG data URI plus text. It expects a string at `choices[0].message.content`. Analysis must match `contracts/scene-result.schema.json`; questions use the selected stored image.

Hugging Face Inference Providers documents compatible image/text chat. `https://router.huggingface.co/v1` is a candidate base; copy the **currently supported model ID** from your provider. A model card alone does not establish router availability. Qwen2.5-VL-7B-Instruct is an Apache-2.0 vision-language candidate, not a model called or bundled in this audit.

In `backend/.env`:

```dotenv
AI_MODE=remote
VLM_BASE_URL=https://YOUR_COMPATIBLE_ENDPOINT/v1
VLM_API_KEY=YOUR_PRIVATE_PROVIDER_TOKEN
VLM_MODEL=EXACT_SUPPORTED_MODEL_ID
VLM_REVISION=PROVIDER_RELEASE_OR_MODEL_COMMIT
VLM_JSON_MODE=false
PROVIDER_TIMEOUT_SECONDS=90
```

Use `VLM_JSON_MODE=true` only if the endpoint accepts the JSON response-format option. Strict parsing applies either way. Keep keys out of Flutter. Restart the backend and reconnect the app after changes. If an exact weight revision is unavailable, record that honestly in the revision label and evaluation notes.

An opt-in smoke test uploads one non-sensitive image and may use provider credits:

```powershell
.\.venv\Scripts\python.exe scripts\check_provider.py C:\dev\test-images\door.jpg
```

Compare the response with the photograph. Valid JSON is not proof of recognition accuracy; no real-model accuracy percentage is established here.

## Optional speech

| Capability | Contract |
|---|---|
| STT | `POST <STT_BASE_URL>/audio/transcriptions`; multipart model, language (en/ar/fr) and WAV; JSON text |
| TTS | `POST <TTS_BASE_URL>/audio/speech`; JSON model/voice/input/response_format=mp3; audio bytes |

Configure `STT_BASE_URL`, `STT_API_KEY`, `STT_MODEL`, and/or `TTS_BASE_URL`, `TTS_API_KEY`, `TTS_MODEL`, `TTS_VOICE`. A compatible remote Whisper implementation and Kokoro implementation are candidates; they are not deployed or live-tested in this package. Verify exact licenses and protocol support. A VLM endpoint does not automatically provide speech.

Voice recordings are mono 16 kHz, 16-bit WAV, stopped by the app at 15 seconds. On Ask AI you review the transcript and tap Ask AI. On Live, a recognized command executes after transcription. Audio is temporary. Typed questions and phone screen readers remain usable without these services.

Restrictions are observations of signs, not proof the user crossed a physical boundary. Continuous video understanding, separate OCR, object boxes and CLIP search are not implemented.

References: https://huggingface.co/docs/inference-providers/tasks/image-text-to-text and https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct

## v0.3 language and task checks

Set optional TTS_VOICE_EN, TTS_VOICE_AR and TTS_VOICE_FR to voice IDs actually supported by the speech service. An empty language-specific setting falls back to TTS_VOICE; this does not translate the text. The provider must support the selected language. Validate a multilingual speech service before promising Arabic speech.

The single-image smoke check accepts --mode describe|read|find, --language en|ar|fr, --target OBJECT and optional --traffic-signals. Find requires a target; other modes reject one. For example:

```powershell
.\.venv\Scripts\python.exe scripts\check_provider.py C:\dev\test-images\bag.jpg --mode find --target "blue bag" --language fr
```

The output includes deterministic observation messages and quality guidance. Record recognition errors separately from schema success. See FEATURES_V03.md and DEVICE_ACCEPTANCE.md for feature boundaries and evaluation cases.
