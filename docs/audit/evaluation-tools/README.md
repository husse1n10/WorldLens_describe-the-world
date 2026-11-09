# Evaluation-tool validation

8 November 2026. This addition changes test/development tools, not production app code or model weights.

- **307 backend cases passed** with the explicit `--webrtc-loopback` option, zero skips. The JUnit file marks that network scope. Only interface discovery for the existing synthetic-stream case is substituted; real peer negotiation, encoded media, the processing boundary and revocation assertions still run.
- The same WebRTC case without that option still fails before streaming at interface enumeration (`getifaddrs`, `PermissionError`). Its original test body and default behavior are retained. Neither run establishes phone/LAN or real face-detector accuracy.
- **15 evaluator tests passed**, covering character errors with digits/punctuation, known/unknown answer judgments, separate failure timings, search-source versus selected-source behavior, negative questions, authentic feedback validation, cloud/demo refusal, credential exclusion and executing the packaged tool against frozen fixture results.
- Existing 68 browser-controller results remain those of the unchanged v0.8.2 web assets; they were not rerun as new UI evidence.
- The evaluator unit responses/timings are fixtures, not measured model accuracy or participant feedback. No target-laptop benchmark or human response has been fabricated. The sample generated signs are already used development cases.

Evidence: `backend-loopback.txt`, `backend-loopback.xml`, `default-webrtc.txt`. See `docs/EVALUATION_WORKFLOW.md` for the actual measurement procedure. The current Windows browser page still showed v0.8.1 when inspected; v0.8.2 browser acceptance requires installing/reloading that update.
