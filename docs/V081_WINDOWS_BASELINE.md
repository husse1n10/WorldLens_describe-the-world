# v0.8.1 Windows camera-free baseline - 8 November 2026

The user's running localhost web app displayed v0.8.1. A targeted UI run exercised eight saved-image analyses and four text questions using the five previously generated, user-provided test images. The camera remained off. No microphone was activated, and audible speech was not verified.

This is a baseline for deciding what to improve next. These known synthetic development images are not a held-out recognition benchmark, and a completed workflow is not automatically a correct model answer. No feature code was changed during this run.

| Check | Observed result | Assessment |
|---|---|---|
| Reception sign, Read, English | Reception office | Expected meaning returned. |
| Reception source question, English | Same reading with the selected frame's capture time | Source-based question flow worked. |
| Three-line library notice | All three lines were translated, including opening hours, returning books and the reception desk | Paragraph recovery worked. Translation is imperfect: keep quiet became remain calm. |
| Bilingual pharmacy sign | Arabic meaning Pharmacy plus independently preserved English Pharmacy | Mixed-script fix worked on the installed runtime. |
| Arabic price card | Numbers not reliable enough to read | Expected conservative withholding. This is not successful numeric recognition. |
| Angled, warm-lit no-smoking sign | No smoking | Expected meaning returned. |
| Unrelated train-timetable memory question | No relevant recent image; cannot answer confidently | Correctly abstained rather than answering from an unrelated sign. |
| No-smoking source question, French | Ne fumez pas, with the selected frame's capture time | French text-answer path worked. Audible French speech remains unverified. |
| Pharmacy question using recent memory | Pharmacy reading, sourced to 7:18:47 pm rather than the newer no-smoking image at 7:20:03 pm | Relevant source retrieval worked for this case. |
| Reception image, Find sign | Cannot reliably identify sign | Recognition miss on a clearly visible sign. Cautious output is appropriate but does not complete the task. |
| Switch Find -> Read with the previous target still entered | Upload accepted; Reception office returned | Stale Find target no longer breaks Read. |
| Switch to Describe with the previous target still entered | Upload accepted; unsupported visual text/number claims withheld; OCR still returned Reception office | Request transition worked, but the model did not provide a useful physical scene description. |

## Decision

The next implementation work should improve visual recognition/object metadata and add measured, conservative image enhancement. Keep the OCR provenance, number safeguards, uncertain replies and source checks while doing so. Another prompt retry alone has not resolved the reception-sign Find/Describe cases.

The first Arabic case visibly loaded the translation model before finishing; subsequent cases reused loaded models. Browser interaction/polling time was not separated from inference, so this run does not publish server latency or cold/warm benchmark numbers. Use the existing timing instrumentation during a dedicated measurement run.

## Evidence and remaining acceptance

The twelve captured UI observations and assessment are in `audit/v081/windows-camera-free-baseline.json`. Core Read, mixed-script preservation, recent-source retrieval, unrelated-memory rejection and mode-transition behavior have now been exercised in the Windows browser.

Still open: useful visual descriptions and Find recognition; real phone video and a separate live dashboard; microphone and audible English/French speech; screen-reader/mobile acceptance; physical deletion; sustained laptop performance; held-out search/answer quality; and actual tester feedback. This run does not establish submission readiness or replace the assignment checklist.
