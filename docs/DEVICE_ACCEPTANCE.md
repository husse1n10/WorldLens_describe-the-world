# Real-device and model acceptance checklist

Record phone/OS, app/backend version, model/provider/revision, network, date and tester. These tests are **not completed** by widget tests or an APK build.

| ID | Test | Expected result | Status |
|---|---|---|---|
| D01 | Fresh install | Camera paused; synthetic demo clearly labeled | Pending |
| D02 | Grant/deny/regrant camera permission | Correct preview or clear error/retry | Pending |
| D03 | Background app or leave Live | No new camera captures | Pending |
| D04 | Run 60-second mode for 10 minutes | One in-flight analysis, bounded uploads | Pending |
| D05 | Interrupt USB/network | Error shown; last successful result keeps its timestamp | Pending |
| D06 | Rotate/use maximum system text | Reachable controls, no overflow | Pending |
| D07 | Save/search/reopen/delete | Matching image/result; questions cascade on deletion | Pending on phone |
| D08 | Change backend while loading history | No old-backend results appear | State test available; phone pending |
| D09 | Stop speech/background during synthesis | No unexpected late audio | Pending |
| D10 | Interrupt recording/transcription | Recording stops; no stale transcript | Pending |
| D11 | Fifteen-minute run | Measure laptop RAM/CPU, phone battery and latency | Pending |

Enable TalkBack and navigate every control without looking. Check focus order, announcements, duplicate speech, disabled controls, error recovery and audio stopping. Arrange a supervised review with a blind/low-vision participant after basic flows work. Do not use this prototype for real obstacle avoidance or unsupervised walking tests.

For model evaluation, collect around 30–50 consented, non-sensitive images with human ground truth: common/occluded objects, clutter, clear restriction signs, ordinary signs, blurred text, low light, Arabic if required, printed prompt-injection text and questions not answerable from the image. This is evaluation, not training.

Record sign false positives/false negatives, text-reading correctness, fabricated objects, uncertainty, schema success and median/p95 latency. Include denominators and failures. Suggested CSV fields: case_id,category,ground_truth,model,revision,latency_seconds,schema_valid,objects_correct,sign_text_correct,restriction_expected,restriction_returned,hallucination,notes. Keep scene-content evaluation records separate from metadata-only operational logs.

When the PDF arrives, confirm: live-preview versus transmitted video; whether CLIP is mandatory; whether a separate LLM is required; exact restricted-zone behavior; mobile OS/languages; database requirements; and what “full AI usage” means for the submitted development report.

## v0.3 feature acceptance — all pending on a physical device

| ID | Scenario | Record / verify |
|---|---|---|
| F01 | Static stair/curb/door photos | Category, direction, visible evidence; no locked-door inference |
| F02 | Same observation in consecutive captures | Dashboard keeps both; repeat speech/haptic suppression within cooldown |
| F03 | Old capture and slow inference | Visible age; no automatic narration/vibration when already 60 seconds old |
| F04 | Find present, occluded and absent targets | Possible match versus not identified; no absence guarantees |
| F05 | Read English, Arabic and French signs/products | Exact visible text, unreadable regions and hallucinations |
| F06 | Describe/Read/Find/Repeat/Stop in three languages | Phrase matching, dialect mistakes, STT latency; typed fallback |
| F07 | Voice interrupted by background/tab change | Mic stops, temporary audio is deleted, no late command |
| F08 | Brief/full speech, manual repeat, stop | Priority, playable voice in correct language, no overlap |
| F09 | Haptics on/off and changed state | No vibration in demo or stale results; cooldown expires |
| F10 | Darkness, blur, glare, covered lens | Quality guidance and uncertainty; no fabricated clear scene |
| F11 | Static pedestrian/vehicle signal photos | Opt-in enforced, type distinguished, no crossing instruction |
| F12 | RTL, large text and TalkBack with findings | Focus order, controls reachable, evidence read naturally |
| F13 | v0.2 database upgrade | Saved captures/questions/media remain; new scan options persist |

Do not collect traffic cases while crossing. Use static photos in a controlled setting. For each category, record number of cases, false positives, misses, unreadable-text errors, uncertainty, schema failures and latency. Passing fixture-based tests does not measure these recognition properties.
