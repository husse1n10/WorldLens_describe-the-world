# v0.8.1 reading and memory fixes

This patch follows the 8 November 2026 camera-free acceptance test. It is not a claim of complete recognition accuracy or physical-device acceptance.

- Specific reading questions now require support for their subject in stored OCR, verified translation or scene metadata. Image similarity alone cannot make a pharmacy/no-smoking photo answer a train-timetable question. Unsupported requests return the existing no-evidence answer and do not invoke answer generation.
- Find targets are included only in Find requests, for saved-image uploads and stream negotiation. A remembered target no longer breaks Read or Describe.
- Arabic OCR preserves successful whole-line agreement. Long lines that fail that check can use word-level recognition only if **every** detected word agrees across tight and padded views. No unstable word or digit is silently omitted. This recovers the three library-notice lines in the generated test image; final full stops are omitted by OCR.
- Verified word boxes narrow broad Arabic evidence regions, preserving the independently recognized English `Pharmacy` word next to Arabic `صيدلية`.
- Describe and Find have at most one corrective retry when the visual model produces unverified writing/numbers or a bare answer. A cautious Find miss is not retried into a positive detection. Existing text/number and route/identity safeguards remain.
- OCR and pipeline revisions are advanced so old evidence is rechecked. Models and dependencies are unchanged.

## Validation

- Full backend suite: 264 passed; one WebRTC integration test still fails before streaming assertions because the execution environment denies network-interface enumeration (`getifaddrs`, EPERM).
- Browser-controller suite: 64 passed.
- Ruff lint and JavaScript syntax checks pass.
- The five generated images were rerun through actual pinned OCR models: reception and angled no-smoking readings retained; all paragraph words recovered; both scripts preserved on the bilingual sign; price remains withheld by the numeric guard.
- The 13 existing generated OCR development cases produced the same Arabic readings before and after the patch, including the same unreadable cases and no Arabic output on Latin-only/blank negatives. This comparison used DejaVu Sans; it is not the user's earlier Tahoma/Windows evaluation or a general accuracy score.
- The self-contained patch ZIP supports private repositories through an authenticated browser download; installation makes no network requests and needs no token. Archive ambiguity, oversize and corruption are rejected before source changes. A subprocess test executes the actual ZIP against a disposable backend.
- Updater tests cover successful replacement, backup preservation, checksum/path/revision/syntax rejection before replacement, and rollback after a simulated write failure.

## Targeted Windows baseline

On 8 November, the running Windows browser app displayed v0.8.1 and was exercised through eight image analyses and four text questions. Paragraph/mixed-script reading, English/French sourced answers, a relevant recent-memory source, unrelated-timetable abstention and the mode transitions worked in these development cases. Find still declined the clear reception sign, and Describe withheld unsupported visual writing/number output instead of providing a useful physical description. See [V081_WINDOWS_BASELINE.md](V081_WINDOWS_BASELINE.md) and its raw UI observations. The bounded retry does not guarantee recognition.

## Still to verify

Camera/microphone, audible speech, phone streaming, real face masking, sustained performance and physical deletion acceptance remain as listed in the full test report. Use `UPGRADE_V081_WINDOWS.md` for the existing ZIP-based installation.
