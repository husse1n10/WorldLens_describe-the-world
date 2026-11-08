---
title: Describe the World Personal Demo
emoji: 👁
colorFrom: green
colorTo: blue
sdk: gradio
sdk_version: 6.30.0
app_file: app.py
pinned: false
license: apache-2.0
---

Optional cloud inference using a pretrained SmolVLM. No training or paid inference-provider API.

Use only a personal Space whose hardware page explicitly shows a $0 option. Free availability and GPU quota depend on your account and may change; this folder does not create or pay for hosting. Prefer private visibility if your account supports it. The default project runs locally and does not require this Space.

Set backend `AI_MODE=hf_space`, `HF_SPACE=your-name/your-space`, and a least-privilege `HF_TOKEN` when required. Keep this token on the backend. The `/describe` API receives only selected protected frames after separate cloud consent. OCR, CLIP retrieval and speech recognition still run on the laptop. Space uploads use Gradio temporary storage with periodic cleanup; revoking local consent cannot retract a request already sent or guarantee the host's deletion.

This optional deployment needs an actual account/Space for a live integration test. The source is provided; no Space was deployed automatically.
