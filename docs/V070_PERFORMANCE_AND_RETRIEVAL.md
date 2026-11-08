# v0.7.0 performance and memory matching

## Implemented behavior

One local model job runs at a time. Questions and voice reserve priority over queued background jobs, including the gap between query embedding and answering. An already running job is not interrupted. Cancelling an awaiting request does not release the model gate until its underlying CPU thread finishes. A stuck model can still delay all model work; there is no hard response-time guarantee.

Repeated questions can reuse OCR already stored with a completed protected frame. Eligibility requires current permission, an unexpired source, unchanged protected-image bytes, the current evidence pipeline revision, matching OCR engine/version, and valid accepted regions. Eligibility is checked after waiting for the model gate. Missing, empty, old, or incompatible metadata triggers fresh OCR. Changed or unavailable sources fail closed. Saving the answer rechecks permission and retention. No second OCR cache or longer retention period is introduced.

English/French local retrieval keeps original query words for printed-text matching and uses an English translation for CLIP and caption matching. OCR and generated-caption overlap are tracked separately internally. A requested Find target or an uncertain/missing Find result is not positive caption evidence. Malformed, nonfinite, zero, differently shaped, and incompatible-model embeddings do not establish matches. Future, expired, unprotected, incomplete, and other-session frames are excluded.

Identical protected-image hashes are grouped before offering choices. Different frames whose leading scores differ by at most 0.03 trigger `needs_selection` with up to three choices. The existing 0.18 CLIP cutoff and new ambiguity margin are uncalibrated heuristics, not confidence percentages. Retrieval can still choose the wrong frame, miss a relevant image, or ask for unnecessary clarification. Only identical images are grouped, not merely similar photographs.

The browser retains the selected source's ID and expiry independently of the latest 12 thumbnail cards. Choices expire locally and clear when the session clears. Saved choice messages remain in history until their own expiry; candidate lists are not persisted. Candidate descriptions are model outputs and can be wrong. Inline choices and activity messages are browser features; Flutter source is retained without new UI parity work.

## Readiness and timings

`/status` exposes content-free activity for local inference, also used by the optional Hugging Face path through LocalModels. The browser polls every three seconds while visible, so brief stages may not appear. It distinguishes first-load activity, working, idle, and failed stages, without repeatedly rewriting unchanged live-region messages. Idle does not certify that every model is preloaded or validated.

The audit summary reports request/background/retention durations plus OCR, vision, embedding, translation, transcription, queue, and retrieval distributions. Each stage separates successful/failed calls and cold/warm samples. No-op translation is excluded; verified OCR reuse is counted separately.

- Cold stage samples include loading and inference together. Loading time is not isolated. For optional hosted vision, cold means first initialization of the local client, not a known cold cloud model.
- Queue and retrieval use the warm label for consistency; they are not cache measurements.
- Nested timings overlap, such as translation within embedding. Do not sum stage p95 values or assume they reconstruct request totals.
- Request totals and rotated logs can mix configurations and cold/warm calls. Record conditions separately.
- Small samples do not establish a speed guarantee. Missing stages in older logs mean no measurement, not zero time. RAM, energy, browser playback and accuracy are not measured.

## Remaining evaluation

No new real-camera accuracy or Windows CPU-speed result is claimed. Regression tests use controlled text, embeddings, stubs and synthetic browser content. Prior OCR development comparisons in the v0.4.2 report are not a new benchmark.

Repeat the original F01–F04 cases and collect local timings, peak RAM, streaming/reconnect behavior and a 30-minute device session. The earlier broader evaluation set remains uncompleted: 60 consented images split across reading, description and Find; ten five-frame retrieval sequences; 30 English/French voice clips; 12 paired instruction tests; and 3–5 usability participants.

For retrieval sequences, label the correct frame or absence of evidence before asking. Count whether the correct frame was offered, whether an automatic answer used the wrong frame, and whether clarification was unnecessary. Keep abstentions, clarifications and correct answers separate. Use held-out examples when tuning thresholds. Existing `evaluate_question.py` traces individual controlled local questions and `evaluate_ocr.py` runs the generated text smoke set; neither is a real-memory accuracy benchmark. Question traces include image-derived text and should remain private.

Arabic remains a separate change: UI strings, right-to-left layout, Arabic-capable OCR/translation, microphone transcription, speech voices, and mixed Arabic/Latin tests all need coverage. The current local language pair remains English/French.
