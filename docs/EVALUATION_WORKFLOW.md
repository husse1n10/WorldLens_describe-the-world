# Reproducible evaluation without opening the camera

These tools address the assignment's speed, search-quality, answer-accuracy and feedback deliverables. They do not invent participant responses or infer correctness from a fluent answer. The sample contains the five previously used generated signs and is clearly labeled development data, not a held-out camera benchmark.

## Record a run on the Windows laptop

Keep the local backend running in one terminal. Open a second PowerShell window in the existing backend folder. With the latest source, run:

```powershell
.\.venv\Scripts\python scripts/evaluate_app.py --sample-generated --images-root "$env:USERPROFILE\Downloads" --output evaluation-results
```

For an existing ZIP installation without the new script, download [WorldLens_test_tools.zip](../updates/WorldLens_test_tools.zip), keep it in Downloads without extracting, and run:

```powershell
.\.venv\Scripts\python "$env:USERPROFILE\Downloads\WorldLens_test_tools.zip" --sample-generated --images-root "$env:USERPROFILE\Downloads" --output evaluation-results
```

The tool uses the existing environment's HTTPX/dotenv packages and reads the app token from the backend's `.env`; the token is not printed or written into results. It connects only to a loopback server, requires local AI, creates its own consented test session, uploads the selected five files through normal normalization/privacy/analysis, then asks four typed questions. It never starts camera/microphone access and does not request cloud processing. The normal server retention policy applies to these new test records. The original Downloads files are not modified.

The runner works with v0.8.1 and v0.8.2 endpoints, allowing a baseline comparison. Install v0.8.2 before collecting acceptance results for its new object/processing features. The server version's capabilities are retained in the run file; do not label an older run as the new version.

Output:

- `run.json`: observed responses, source/candidate case IDs, raw accepted OCR and actual wall timings, including failed cases.
- `summary.json` and `summary.md`: counts, latency samples/median/nearest-rank p95, raw OCR character errors, relevant/irrelevant source behavior and the state of manual judgments/feedback.
- `judgments.json`: empty answer/feedback entries plus the completed question IDs to review. An existing operator-edited file is preserved.

The image measurements include upload, polling, queue wait, loading and analysis readiness. Question measurements cover the typed HTTP request through its reply. They do not measure audible speech, camera/phone latency or isolated model speed. Inspect sample counts and failures. Use `scripts/summarize_performance.py` for separate cold/warm server-stage observations; the evaluator does not guess which models were cold.

## Judge answers and collect actual feedback

Compare the recorded answers with the original images. Add only reviewed question IDs under `answers`, using `correct`, `incorrect`, `appropriate_abstention` or `unnecessary_abstention`. Keep uncertain-but-appropriate replies separate from factual answers. Add actual consenting testers under `feedback`, with an anonymous tester ID, one integer rating from 1 to 5 and an optional comment. Never fill ratings or quotes on someone's behalf.

Example format, using real IDs from your completed run when you fill it:

```json
{
  "answers": {},
  "feedback": []
}
```

Rescore the frozen observations without uploading again:

```powershell
.\.venv\Scripts\python "$env:USERPROFILE\Downloads\WorldLens_test_tools.zip" --summarize evaluation-results\run.json --judgments evaluation-results\judgments.json --output evaluation-results
```

Unjudged answers remain **not measured**; missing feedback remains **not collected**. Accuracy among correct/incorrect judgments is shown separately from abstentions and coverage. Selected-frame questions do not count as semantic-search tests. Search counts reflect the sources actually returned/offered by the API, not an unavailable full ranking. Negative questions are correct only when the request completes with no evidence, never merely because a request failed.

OCR uses Unicode NFKC and whitespace normalization, preserving punctuation and digits. The library notice's omitted full stops therefore count as character errors. Raw OCR correctness does not establish translation quality or permission to state an unreliable price; those require separate answer judgments. The five sample signs do not measure general object-detection accuracy. Use consented additional scenes with ground truth for the final report.

## Synthetic WebRTC integration

The default integration test remains unchanged. This restricted execution environment cannot enumerate network interfaces, so its normal discovery path is blocked. An explicit test-only option supplies IPv4 loopback for that single synthetic-stream test:

```powershell
.\.venv\Scripts\python -m pytest -q tests/test_v04.py::test_real_webrtc_sends_only_processed_video_and_stops_on_revoke --webrtc-loopback
```

Only interface discovery is substituted. Actual ICE/DTLS/RTP negotiation, encoded video, a processing-boundary test double, bounded buffers and revocation still run. This proves the synthetic transport/processing boundary, not the accuracy of the real face detector or a phone/LAN connection. No real camera/microphone or people are used. JUnit output marks this network scope explicitly. Final real-device streaming, consented face coverage, voice, accessibility and physical deletion acceptance remain open.
