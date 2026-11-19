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

## Android and website release test

Use one checkout for the APK, the backend and its web assets. Start the backend using the existing test environment and model cache. Open its `/app` on a phone browser and `/dashboard` on the laptop. In Android Settings, connect the APK to that same backend. Record the commit, phone model, Android version and backend mode. Use a test account and objects or signs you have permission to photograph.

| Task | What the tester should observe |
|---|---|
| Home and accessibility | With TalkBack enabled, swipe through Home. Each card has one named action. Find an object focuses the target field on the website. On Android, raise text to 200% and confirm Start, Repeat and Stop remain reachable. |
| Find a chair or backpack | Remain stationary while a helper moves one object between left, center and right. Check that each fresh change is announced once, Repeat works, and removing the target clears the previous direction. |
| Read a sign | Use one English and one Arabic sign. Check guided capture, manual capture, replay and stop. Record time to capture, exact OCR mistakes and repeated prompts on both clients. |
| Ask about a photo | Ask from an explicitly selected frame, switch to another frame, then ask again. Verify the answer and thumbnail refer to your selection. Save and compare two notices from the same session in Memory. |
| Share and withdraw | Leave dashboard sharing off for the first session. Start a second session with sharing on. Verify the laptop viewer sees only consented, face-protected output. Use Stop & delete and check removal from both clients. |
| Cloud interruption | On the test backend, set the relevant monthly submission limit to zero and restart. Read a fresh sign. Verify local fallback and an unchanged Azure submissions counter in dashboard settings. Restore the previous limit afterward. |
| Distance on Android | In Find, stop live capture, choose one supported target and open Measure distance. Check how an unsupported device, two matching objects, loss of tracking, a turned-away camera and cancellation are reported. In each case a reliable target measurement should be absent. |

For the experimental distance check, measure from the rear camera to a stationary target using a tape. Use 0.75, 1, 1.5, 2 and 3 metres, two objects, two lighting conditions and three attempts per combination. Log the reference distance, spoken distance or unavailable, and seconds to result for every attempt. Report both the proportion of spoken estimates within 0.5 m and the proportion of well-lit attempts with a reading. Suggested demonstration thresholds are 90% within 0.5 m and 80% availability in good light. Keep the measurement experimental until these trials and the assistive-technology checks are recorded.
